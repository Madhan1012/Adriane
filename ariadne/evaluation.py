"""Phase 4: Backtest-Style Scenario Suite, Network Bottleneck Ranking, Figures & Exports.

Note on terminology (SPEC Section 11):
- "Backtest-style" means replaying a fixed library of scripted and seeded-random
  disruption scenarios across policies P0, P1, and P2 under identical inputs,
  paired with parameter sensitivity sweeps. It does NOT claim historical cascade matching.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ariadne.cascade import run_cascade_simulation
from ariadne.disruption import (
    Disruption,
    build_scripted_scenarios,
    make_edge_key,
    sample_random_disruptions,
)
from ariadne.rerouter import compare_policies_on_scenario
from ariadne.sensitivity import run_sensitivity_sweep


def run_backtest_suite(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    config: dict[str, Any],
    n_random: int | None = None,
    seed: int | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Evaluate P0, P1, P2 across scripted scenarios + seeded ML-1 random disruptions."""
    baseline = run_cascade_simulation(hubs_df, corridors_df, shipments_df, config, disruptions=[])

    scripted = build_scripted_scenarios(hubs_df, corridors_df, shipments_df)
    random_scens = sample_random_disruptions(
        hubs_df,
        corridors_df,
        shipments_df,
        config,
        n_scenarios=n_random,
        seed=seed,
    )

    all_scenarios: list[tuple[str, Disruption]] = [
        *[("scripted", s) for s in scripted],
        *[("random", s) for s in random_scens],
    ]

    rows: list[dict[str, Any]] = []
    for suite_name, scen in all_scenarios:
        pol_map = compare_policies_on_scenario(
            hubs_df=hubs_df,
            corridors_df=corridors_df,
            shipments_df=shipments_df,
            disruptions=[scen],
            config=config,
            baseline_result=baseline,
        )
        for pol, res in pol_map.items():
            m = res.cascade_result.metrics
            tots = res.cost_summary["totals_by_tier"]
            sav = res.cost_summary["net_saving_vs_p0"]
            rows.append(
                {
                    "suite": suite_name,
                    "scenario_id": scen.disruption_id,
                    "target_type": scen.target_type,
                    "target_id": scen.target_id,
                    "mode": scen.mode,
                    "start_time_h": scen.start_time_h,
                    "duration_h": scen.duration_h,
                    "capacity_multiplier": scen.capacity_multiplier,
                    "policy": pol,
                    "affected": len(res.affected_shipment_ids),
                    "rerouted": len(res.route_overrides),
                    "infeasible": len(res.infeasible_ids),
                    "late_shipments": m["late_shipments"],
                    "total_delay_hours": m["total_delay_hours"],
                    "overloaded_secondary_edges": m["overloaded_secondary_edges"],
                    "cascade_depth_hops": m["cascade_depth_hops"],
                    "cascade_depth_hours": m["cascade_depth_hours"],
                    "cost_low_usd": tots["low"]["total"],
                    "cost_base_usd": tots["base"]["total"],
                    "cost_high_usd": tots["high"]["total"],
                    "saving_vs_p0_low_usd": sav.get("low", 0.0),
                    "saving_vs_p0_base_usd": sav.get("base", 0.0),
                    "saving_vs_p0_high_usd": sav.get("high", 0.0),
                    "p2_cap_violations": res.capacity_violations_p2_check,
                }
            )

    df = pd.DataFrame(rows)
    summary = summarize_backtest_results(df)
    return df, summary


def summarize_backtest_results(scenario_df: pd.DataFrame) -> dict[str, Any]:
    """Compute policy-level averages, win counts, and herding frequency across scenarios."""
    if scenario_df.empty:
        return {}

    per_policy: dict[str, dict[str, Any]] = {}
    for pol, grp in scenario_df.groupby("policy"):
        per_policy[str(pol)] = {
            "n_scenarios": int(len(grp)),
            "mean_late_shipments": round(float(grp["late_shipments"].mean()), 2),
            "mean_delay_hours": round(float(grp["total_delay_hours"].mean()), 2),
            "median_delay_hours": round(float(grp["total_delay_hours"].median()), 2),
            "mean_secondary_overloads": round(float(grp["overloaded_secondary_edges"].mean()), 2),
            "mean_infeasible": round(float(grp["infeasible"].mean()), 2),
            "mean_cost_base_usd": round(float(grp["cost_base_usd"].mean()), 2),
            "mean_saving_vs_p0_low_usd": round(float(grp["saving_vs_p0_low_usd"].mean()), 2),
            "mean_saving_vs_p0_base_usd": round(float(grp["saving_vs_p0_base_usd"].mean()), 2),
            "mean_saving_vs_p0_high_usd": round(float(grp["saving_vs_p0_high_usd"].mean()), 2),
            "total_p2_cap_violations": int(grp["p2_cap_violations"].sum()),
        }

    # Pairwise scenario comparisons (only scenarios with affected > 0)
    piv_delay = scenario_df.pivot(index="scenario_id", columns="policy", values="total_delay_hours")
    piv_ovl = scenario_df.pivot(index="scenario_id", columns="policy", values="overloaded_secondary_edges")
    piv_cost = scenario_df.pivot(index="scenario_id", columns="policy", values="cost_base_usd")
    affected_scens = set(scenario_df.loc[scenario_df["affected"] > 0, "scenario_id"])

    n_aff = len(affected_scens)
    p1_herding_vs_p0 = 0
    p2_strictly_less_delay_than_p1 = 0
    p2_le_delay_than_p0 = 0
    p2_beats_p0_cost = 0
    p1_beats_p2_cost = 0

    for sid in affected_scens:
        if sid not in piv_delay.index:
            continue
        if piv_ovl.loc[sid, "P1"] > piv_ovl.loc[sid, "P0"]:
            p1_herding_vs_p0 += 1
        if piv_delay.loc[sid, "P2"] < piv_delay.loc[sid, "P1"] - 1e-6:
            p2_strictly_less_delay_than_p1 += 1
        if piv_delay.loc[sid, "P2"] <= piv_delay.loc[sid, "P0"] + 1e-6:
            p2_le_delay_than_p0 += 1
        if piv_cost.loc[sid, "P2"] < piv_cost.loc[sid, "P0"] - 1e-6:
            p2_beats_p0_cost += 1
        if piv_cost.loc[sid, "P1"] < piv_cost.loc[sid, "P2"] - 1e-6:
            p1_beats_p2_cost += 1

    return {
        "total_scenarios": int(scenario_df["scenario_id"].nunique()),
        "scenarios_with_affected_shipments": int(n_aff),
        "per_policy": per_policy,
        "comparisons_on_affected_scenarios": {
            "p1_herding_increased_overloads_vs_p0": int(p1_herding_vs_p0),
            "p2_strictly_lower_delay_than_p1": int(p2_strictly_less_delay_than_p1),
            "p2_lower_or_equal_delay_vs_p0": int(p2_le_delay_than_p0),
            "p2_lower_base_cost_than_p0": int(p2_beats_p0_cost),
            "p1_lower_base_cost_than_p2": int(p1_beats_p2_cost),
        },
    }


def rank_network_bottlenecks(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    config: dict[str, Any],
    top_n_hubs: int = 12,
    top_n_edges: int = 12,
    start_time_h: float = 48.0,
    duration_h: float = 48.0,
) -> pd.DataFrame:
    """Rank top-traffic hubs and corridors by standardized 48h full-closure damage (P0 vs P2)."""
    baseline = run_cascade_simulation(hubs_df, corridors_df, shipments_df, config, disruptions=[])

    hub_hits: dict[str, int] = {}
    edge_hits: dict[tuple[str, str, str], int] = {}
    for row in shipments_df.itertuples(index=False):
        h_seq = json.loads(row.planned_path_hubs)
        m_seq = json.loads(row.planned_path_modes)
        for h in h_seq:
            hub_hits[h] = hub_hits.get(h, 0) + 1
        for i, m in enumerate(m_seq):
            key = (h_seq[i], h_seq[i + 1], m)
            edge_hits[key] = edge_hits.get(key, 0) + 1

    hub_meta = hubs_df.set_index("hub_id")[["name", "iso3", "hub_type"]].to_dict(orient="index")

    top_hubs = sorted(hub_hits.items(), key=lambda kv: (-kv[1], kv[0]))[:top_n_hubs]
    top_edges = sorted(edge_hits.items(), key=lambda kv: (-kv[1], kv[0]))[:top_n_edges]

    rows: list[dict[str, Any]] = []

    for hid, hits in top_hubs:
        meta = hub_meta.get(hid, {})
        scen = Disruption(
            disruption_id=f"BN_NODE_{hid}",
            target_type="node",
            target_id=hid,
            start_time_h=start_time_h,
            duration_h=duration_h,
            capacity_multiplier=0.0,
            mode=str(meta.get("hub_type", "hub")),
            cause="bottleneck_probe",
        )
        pol_map = compare_policies_on_scenario(
            hubs_df, corridors_df, shipments_df, [scen], config, policies=("P0", "P2"), baseline_result=baseline
        )
        p0_m = pol_map["P0"].cascade_result.metrics
        p2_m = pol_map["P2"].cascade_result.metrics
        p0_d = float(p0_m["total_delay_hours"])
        p2_d = float(p2_m["total_delay_hours"])
        red_pct = ((p0_d - p2_d) / p0_d * 100.0) if p0_d > 0 else 0.0

        rows.append(
            {
                "element_type": "node",
                "target_id": hid,
                "label": f"{meta.get('name', hid)} ({meta.get('iso3', '?')})",
                "mode_or_type": str(meta.get("hub_type", "hub")),
                "baseline_shipments_touching": int(hits),
                "p0_late": int(p0_m["late_shipments"]),
                "p0_delay_hours": round(p0_d, 2),
                "p2_late": int(p2_m["late_shipments"]),
                "p2_residual_delay_hours": round(p2_d, 2),
                "p2_infeasible": int(len(pol_map["P2"].infeasible_ids)),
                "p2_delay_reduction_pct": round(red_pct, 1),
                "p2_saving_base_usd": float(pol_map["P2"].cost_summary["net_saving_vs_p0"].get("base", 0.0)),
            }
        )

    for (u, v, m), hits in top_edges:
        ekey = make_edge_key(u, v, m)
        u_name = hub_meta.get(u, {}).get("name", u)
        v_name = hub_meta.get(v, {}).get("name", v)
        scen = Disruption(
            disruption_id=f"BN_EDGE_{u}_{v}_{m}",
            target_type="edge",
            target_id=ekey,
            start_time_h=start_time_h,
            duration_h=duration_h,
            capacity_multiplier=0.0,
            mode=m,
            cause="bottleneck_probe",
        )
        pol_map = compare_policies_on_scenario(
            hubs_df, corridors_df, shipments_df, [scen], config, policies=("P0", "P2"), baseline_result=baseline
        )
        p0_m = pol_map["P0"].cascade_result.metrics
        p2_m = pol_map["P2"].cascade_result.metrics
        p0_d = float(p0_m["total_delay_hours"])
        p2_d = float(p2_m["total_delay_hours"])
        red_pct = ((p0_d - p2_d) / p0_d * 100.0) if p0_d > 0 else 0.0

        rows.append(
            {
                "element_type": "edge",
                "target_id": ekey,
                "label": f"{u_name} -> {v_name} [{m}]",
                "mode_or_type": m,
                "baseline_shipments_touching": int(hits),
                "p0_late": int(p0_m["late_shipments"]),
                "p0_delay_hours": round(p0_d, 2),
                "p2_late": int(p2_m["late_shipments"]),
                "p2_residual_delay_hours": round(p2_d, 2),
                "p2_infeasible": int(len(pol_map["P2"].infeasible_ids)),
                "p2_delay_reduction_pct": round(red_pct, 1),
                "p2_saving_base_usd": float(pol_map["P2"].cost_summary["net_saving_vs_p0"].get("base", 0.0)),
            }
        )

    return pd.DataFrame(rows).sort_values(by=["p0_delay_hours", "p0_late"], ascending=[False, False]).reset_index(drop=True)


def generate_study_figures(
    scenario_df: pd.DataFrame,
    bottlenecks_df: pd.DataFrame,
    sensitivity_df: pd.DataFrame,
    figures_dir: Path | str,
) -> list[Path]:
    """Generate clean publication-ready Matplotlib figures for the Major Project report."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return []

    out = Path(figures_dir)
    out.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []

    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "axes.edgecolor": "#d2d2d7",
            "axes.linewidth": 0.9,
            "axes.grid": True,
            "grid.color": "#e5e5ea",
            "grid.linestyle": "--",
            "grid.alpha": 0.7,
        }
    )

    colors = {"P0": "#c0392b", "P1": "#d97706", "P2": "#0071e3"}

    # Figure 1: Policy Comparison Pareto (Mean Delay Hours vs Mean Base Cost)
    if not scenario_df.empty:
        fig, ax = plt.subplots(figsize=(7.5, 4.8), dpi=180)
        for pol in ("P0", "P1", "P2"):
            sub = scenario_df[scenario_df["policy"] == pol]
            if sub.empty:
                continue
            mean_d = float(sub["total_delay_hours"].mean())
            mean_c = float(sub["cost_base_usd"].mean()) / 1e6
            ax.scatter([mean_d], [mean_c], s=180, color=colors[pol], label=pol, zorder=4)
            ax.annotate(
                f"  {pol}\n  ({mean_d:.1f} h, ${mean_c:.3f}M)",
                (mean_d, mean_c),
                fontsize=9,
                fontweight="bold",
                color=colors[pol],
            )
        ax.set_title("Policy Comparison: Mean Delay vs. Mean Total Cost (All Scenarios)", fontsize=11, fontweight="bold")
        ax.set_xlabel("Mean Total Delay-Hours per Scenario (lower is better)")
        ax.set_ylabel("Mean Total Base Cost ($ Millions, lower is better)")
        ax.legend(frameon=True)
        fig.tight_layout()
        p1 = out / "fig1_pareto_delay_vs_cost.png"
        fig.savefig(p1)
        plt.close(fig)
        saved.append(p1)

    # Figure 2: Top 10 Network Bottlenecks (P0 vs P2 Residual Delay)
    if not bottlenecks_df.empty:
        top10 = bottlenecks_df.head(10).iloc[::-1]
        fig, ax = plt.subplots(figsize=(9.0, 5.2), dpi=180)
        y = np.arange(len(top10))
        h = 0.38
        ax.barh(y + h / 2, top10["p0_delay_hours"], height=h, color="#c0392b", alpha=0.85, label="P0 (Do Nothing)")
        ax.barh(y - h / 2, top10["p2_residual_delay_hours"], height=h, color="#0071e3", alpha=0.9, label="P2 (Capacity-Aware)")
        ax.set_yticks(y)
        ax.set_yticklabels([lbl[:42] for lbl in top10["label"]], fontsize=8.5)
        ax.set_xlabel("Total Delay-Hours under 48h Full Closure")
        ax.set_title("Top 10 Network Bottlenecks: Unmitigated (P0) vs. Residual Delay (P2)", fontsize=11, fontweight="bold")
        ax.legend(frameon=True)
        fig.tight_layout()
        p2 = out / "fig2_bottleneck_ranking.png"
        fig.savefig(p2)
        plt.close(fig)
        saved.append(p2)

    # Figure 3: Sensitivity Sweep (Delay & Secondary Overloads across Capacity & BPR)
    if not sensitivity_df.empty:
        points = list(dict.fromkeys(sensitivity_df["sweep_point"]))
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.0, 4.5), dpi=180)
        x = np.arange(len(points))
        w = 0.25
        for idx, pol in enumerate(("P0", "P1", "P2")):
            sub = sensitivity_df[sensitivity_df["policy"] == pol].set_index("sweep_point").reindex(points)
            ax1.bar(x + (idx - 1) * w, sub["total_delay_hours"], width=w, color=colors[pol], label=pol)
            ax2.bar(x + (idx - 1) * w, sub["overloaded_secondary_edges"], width=w, color=colors[pol], label=pol)
        ax1.set_xticks(x)
        ax1.set_xticklabels(points, rotation=20)
        if (sensitivity_df["total_delay_hours"] > 0).any():
            ax1.set_yscale("log")
            ax1.set_ylabel("Total Delay-Hours (log scale)")
        else:
            ax1.set_ylabel("Total Delay-Hours")
        ax1.set_title("Delay Sensitivity Across Capacity & BPR")
        ax1.legend()

        ax2.set_xticks(x)
        ax2.set_xticklabels(points, rotation=20)
        ax2.set_ylabel("Secondary Overloaded Edges")
        ax2.set_title("Herding / Spillover Sensitivity (P1 vs P2)")
        ax2.legend()
        fig.tight_layout()
        p3 = out / "fig3_sensitivity_sweep.png"
        fig.savefig(p3)
        plt.close(fig)
        saved.append(p3)

    # Figure 4: Low / Base / High Net Saving Range vs P0 (Scripted + Random Mean)
    if not scenario_df.empty:
        fig, ax = plt.subplots(figsize=(7.5, 4.5), dpi=180)
        pols = ["P1", "P2"]
        x = np.arange(len(pols))
        lows, bases, highs = [], [], []
        for pol in pols:
            sub = scenario_df[scenario_df["policy"] == pol]
            lows.append(float(sub["saving_vs_p0_low_usd"].mean()) / 1e3)
            bases.append(float(sub["saving_vs_p0_base_usd"].mean()) / 1e3)
            highs.append(float(sub["saving_vs_p0_high_usd"].mean()) / 1e3)
        yerr_low = [max(0.0, b - l) for b, l in zip(bases, lows)]
        yerr_high = [max(0.0, h - b) for b, h in zip(bases, highs)]
        ax.bar(x, bases, width=0.45, color=[colors["P1"], colors["P2"]], alpha=0.88)
        ax.errorbar(x, bases, yerr=[yerr_low, yerr_high], fmt="none", ecolor="#1d1d1f", elinewidth=1.5, capsize=6)
        ax.axhline(0.0, color="#6e6e73", linewidth=1.0)
        ax.set_xticks(x)
        ax.set_xticklabels(["P1 (Greedy)", "P2 (Capacity-Aware)"])
        ax.set_ylabel("Mean Net Saving vs. P0 ($ Thousands, Low / Base / High)")
        ax.set_title("Mean Net Cost Saving vs. P0 Across All Scenarios (Low–High Band)", fontsize=11, fontweight="bold")
        fig.tight_layout()
        p4 = out / "fig4_net_savings_range.png"
        fig.savefig(p4)
        plt.close(fig)
        saved.append(p4)

    return saved


def export_phase4_study(
    hubs_df: pd.DataFrame,
    corridors_df: pd.DataFrame,
    shipments_df: pd.DataFrame,
    config: dict[str, Any],
    output_dir: Path | str,
    n_random: int | None = None,
    top_n_bottlenecks: int = 12,
) -> dict[str, Any]:
    """Run the full Phase 4 backtest-style study, bottleneck ranking, sensitivity, figures, and exports."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    scenario_df, summary = run_backtest_suite(
        hubs_df, corridors_df, shipments_df, config, n_random=n_random
    )
    bottlenecks_df = rank_network_bottlenecks(
        hubs_df, corridors_df, shipments_df, config, top_n_hubs=top_n_bottlenecks, top_n_edges=top_n_bottlenecks
    )

    scripted = build_scripted_scenarios(hubs_df, corridors_df, shipments_df)
    target_scen = next((s for s in scripted if "MARITIME_CORRIDOR" in s.disruption_id), scripted[0])
    sensitivity_df = run_sensitivity_sweep(
        hubs_df, corridors_df, shipments_df, [target_scen], config, scenario_label=target_scen.disruption_id
    )

    scenario_path = out / "backtest_scenarios.csv"
    bottleneck_path = out / "bottleneck_ranking.csv"
    sensitivity_path = out / "sensitivity_sweep.csv"
    summary_path = out / "study_summary.json"

    scenario_df.to_csv(scenario_path, index=False)
    bottlenecks_df.to_csv(bottleneck_path, index=False)
    sensitivity_df.to_csv(sensitivity_path, index=False)
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    figures = generate_study_figures(scenario_df, bottlenecks_df, sensitivity_df, out / "figures")

    # Export structured Markdown report
    md_path = out / "phase4_study_report.md"
    per_pol = summary.get("per_policy", {})
    comp = summary.get("comparisons_on_affected_scenarios", {})
    lines = [
        "# Ariadne Phase 4 — Backtest-Style Evaluation & Bottleneck Study",
        "",
        "> **Methodological Note:** Ariadne is a *simulation-based digital twin prototype*. "
        "Because AfTS-Db v3 lacks edge capacities, freight tariffs, observed shipment demand, and "
        "historical cascade logs, \"backtest-style\" here denotes replaying a fixed library of scripted "
        "and seeded-random (ML-1) disruption scenarios across policies P0, P1, and P2 on identical inputs "
        "with parameter sensitivity sweeps.",
        "",
        f"- **Study Region:** {config['network_rules']['region_selection']['selected_study_region']['name']}",
        f"- **Seed:** `{config['meta']['seed']}`",
        f"- **Total Scenarios Evaluated:** `{summary.get('total_scenarios', 0)}` (`{summary.get('scenarios_with_affected_shipments', 0)}` with affected shipments)",
        "",
        "## 1. Policy Comparison Summary (Mean Across All Scenarios)",
        "",
        "| Policy | Mean Late | Mean Delay (h) | Mean Sec. Overloads | Mean Infeasible | Mean Cost Base ($) | Mean Net Saving vs P0 (Low / Base / High $) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for pol in ("P0", "P1", "P2"):
        if pol not in per_pol:
            continue
        p = per_pol[pol]
        lines.append(
            f"| **{pol}** | {p['mean_late_shipments']:.2f} | {p['mean_delay_hours']:.2f} | "
            f"{p['mean_secondary_overloads']:.2f} | {p['mean_infeasible']:.2f} | "
            f"{p['mean_cost_base_usd']:,.2f} | "
            f"{p['mean_saving_vs_p0_low_usd']:,.0f} / {p['mean_saving_vs_p0_base_usd']:,.0f} / {p['mean_saving_vs_p0_high_usd']:,.0f} |"
        )

    lines.extend(
        [
            "",
            "## 2. Pairwise Policy & Herding Findings (Scenarios with Affected Shipments)",
            "",
            f"- Scenarios where **P1 herding increased secondary overloads vs. P0**: `{comp.get('p1_herding_increased_overloads_vs_p0', 0)}`",
            f"- Scenarios where **P2 achieved strictly lower delay than P1**: `{comp.get('p2_strictly_lower_delay_than_p1', 0)}`",
            f"- Scenarios where **P2 achieved lower or equal delay vs. P0**: `{comp.get('p2_lower_or_equal_delay_vs_p0', 0)}`",
            f"- Scenarios where **P2 achieved lower base cost than P0**: `{comp.get('p2_lower_base_cost_than_p0', 0)}`",
            f"- Scenarios where **P1 achieved lower base cost than P2**: `{comp.get('p1_lower_base_cost_than_p2', 0)}`",
            f"- Total **P2 capacity violations (T4 check)**: `{per_pol.get('P2', {}).get('total_p2_cap_violations', 0)}`",
            "",
            "## 3. Top 10 Network Bottlenecks (48h Full Closure)",
            "",
            "| Rank | Type | Element | Mode/Type | P0 Delay (h) | P2 Residual Delay (h) | Delay Reduction (%) | P2 Infeasible |",
            "| ---: | :--- | :--- | :--- | ---: | ---: | ---: | ---: |",
        ]
    )
    for rank, row in enumerate(bottlenecks_df.head(10).itertuples(index=False), start=1):
        lines.append(
            f"| {rank} | {row.element_type} | {row.label} | {row.mode_or_type} | "
            f"{row.p0_delay_hours:,.1f} | {row.p2_residual_delay_hours:,.1f} | "
            f"{row.p2_delay_reduction_pct:.1f}% | {row.p2_infeasible} |"
        )

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "scenario_df": scenario_df,
        "bottlenecks_df": bottlenecks_df,
        "sensitivity_df": sensitivity_df,
        "summary": summary,
        "paths": {
            "scenarios": scenario_path,
            "bottlenecks": bottleneck_path,
            "sensitivity": sensitivity_path,
            "summary": summary_path,
            "report_md": md_path,
            "figures": figures,
        },
    }
