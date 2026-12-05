# Agent Session Log — Ariadne

## 2026-12-02 — Context Onboarding, Phase 0c Status Review & Ground Rules

### What was done
- Reviewed repository structure, `README.md`, `docs/SPEC.md`, `requirements.txt`, `requirements-gpu-cu12.txt`, `REPORTS/AGENT/phase0c_handoff.md`, `REPORTS/User/phase0_user_report.md`, and all three Claude answer files (`phase0_answers_for_claude.md`, `phase0b_answers.md`, `phase0c_answers.md`).
- Verified Phase 0c completion status:
  - `REPORTS/Claude/phase0c_answers.md` is complete with all 13 required answers (Q13 = NO, nothing blocked or unfinished).
  - Phase 0c generated `results/` and `prepared_graph.npz` are gitignored and absent on this light CPU machine (run was completed on the GPU/heavy machine).
  - Review of Phase 0c in `README.md` accepted the core findings, rejected two outputs (edge-derived region groups and fragmented-graph circuity check), and documented proposed decisions pending user approval before Phase 1.
- Created `REPORTS/AGENT/INSTRUCTION.md` codifying the user's 8 ground rules and project invariants.
- Created `REPORTS/User/phase0_user_report.html` summarizing Phase 0/0b/0c completion, key findings, rejected outputs, pending decisions, and next steps toward Phase 1.

### Current state
- **Phase 0 / 0b / 0c:** Complete (execution & reporting done).
- **Pending before Phase 1:** User approval of Phase 0c proposed decisions in `README.md`, downloading Natural Earth admin-0 boundaries, and freezing the parameter table.
- **Core package (`ariadne/`, `tests/`, `config/`, `scripts/`):** Empty scaffolds; ready for Phase 1 once decisions are frozen.

## 2026-12-04 — Natural Earth Dataset Organization & User Report Redesign

### What was done
- Verified extracted Natural Earth admin-0 datasets in `data/raw/ne_countries/` (`ne_10m_admin_0_countries.shp`, lakes filled in — authoritative for country adjacency) and `data/raw/ne_countries_lakes/` (`ne_10m_admin_0_countries_lakes.shp`, lakes carved out — suitable for visual plotting).
- Updated `REPORTS/User/user_report.html` (renamed by user from `phase0_user_report.html`):
  - Switched to a macOS-inspired light theme with Apple system font stack (`-apple-system`, `SF Pro Text`, `SF Mono`) and rounded card/table corners.
  - Added a dedicated **Section 2: Why Each Completed Phase Was Run** containing the Phase 0 / 0b / 0c rationale table.
  - Removed unconfirmed/proposed decisions and stale notes (uncommitted `README.md` note, un-downloaded Natural Earth task, unapproved Phase 1 design proposals), keeping only confirmed facts and workspace state.

### Current state
- **Phase 0 / 0b / 0c:** Complete and documented in `REPORTS/User/user_report.html`.
- **Datasets ready:** `data/raw/afts-db/` (read-only), `data/raw/ne_countries/`, and `data/raw/ne_countries_lakes/`.
- **Core package (`ariadne/`, `tests/`, `config/`, `scripts/`):** Clean scaffolds ready for Phase 1.
- **Confirmed Phase 0c → Phase 1 Decisions (approved 2026-12-04, Option A for all 5):**
  1. Close Phase 0 (no Phase 0d).
  2. Network = open rail + all road classes (class-based speeds) + freight-usable transfers (`1,842` links; passenger links as optional sensitivity run).
  3. Hubs = all seaports + all IWW ports + airports with ≥1 airline route.
  4. Region = selected after building the hub graph using `data/raw/ne_countries/` (`ADM0_A3`/`ISO_A3_EH`, Somaliland → `SOM`).
  5. Sea-to-land transfer times = AfTS-Db seaport `time_*_h` where present, with a documented fill rule for missing ~31%.
- **Frozen parameter config (`config/parameters.yaml`):** Created and frozen on 2026-12-04 with full provenance tags (`dataset`, `cited`, `assumed`) covering network rules, road-class speed ladder, low/base/high linehaul & transfer costs, seaport `time_*_h` median fill, load-factor capacity calibration (`50%–75%`, base `65%`, sweep `0.7×/1.0×/1.3×`), BPR defaults (`0.15, 4.0`), and simulation scale (`seed=20261201`).
- **User Report (`REPORTS/User/user_report.html`):** Upgraded to a multi-page macOS light-theme report with a sticky frosted-glass navbar switching between 4 dedicated pages (`Overview`, `Why Each Phase`, `Phase 0c Evidence`, and `Decisions & Config`).
- **Phase 1 Network Builder implemented (2026-12-04):**
  - Created `ariadne/config.py` (loads & validates `config/parameters.yaml`), `ariadne/regions.py` (Natural Earth Admin-0 adjacency with `ADM0_A3`/`ISO_A3_EH` & `SOL -> SOM` + contiguous 4–7 country region ranking), and `ariadne/network_builder.py` (read-only AfTS-Db v3 loader, in-memory `EPSG:3395 -> EPSG:4326` maritime reprojection, single-pass low-RAM `scipy.sparse` hub-to-hub corridor contraction with direct-corridor pruning, NetworkX abstracted multigraph, validation + road circuity checks, CSV/JSON persistence).
  - Created `tests/test_network_builder.py` (unit + acceptance tests) and `scripts/build_network.py` (CLI runner).
  - Updated `requirements.txt` with `pyyaml`, `networkx`, and `pytest`.
- **Phase 1a Network Builder executed & verified (2026-12-04):**
  - `pytest -v tests/test_network_builder.py`: **5/5 PASSED**.
  - `scripts/build_network.py` completed in `301.9s` on CPU and saved `data/processed/network/{hubs.csv, corridors.csv, region_candidates.csv, network_summary.json}`.
  - **Verified network metrics:** `371` active hubs, `4,106` multimodal corridors (`1,726` road, `1,064` maritime, `1,034` air, `142` rail, `140` IWW), **1 connected component (100% hub connectivity, 0 orphans)**, valid WGS84 coordinates, positive edge attributes, road circuity `min=1.0651`, `median=1.4556` (`all_ge_one=true`).
  - Missing Natural Earth `ADM0_A3` codes reported cleanly: `['ESH', 'MYT', 'REU', 'SSD']` (`ESH`/`SSD` use `SAH`/`SDS` in Natural Earth).
- **Study Region Locked & Phase 1b Shipment Generator Implemented (2026-12-04):**
  - Locked study region in `config/parameters.yaml`: **North-West Africa Multimodal Corridor** (`DZA;EGY;LBY;MAR;NER;NGA;TUN` — `111/111` hubs, 100% connected, all 5 modes active, `16,016 km` open rail, `1,217` internal corridors).
  - Created `ariadne/shipment_generator.py` (mode-expanded routing graph with intermodal transfer times & handling fees, within-type normalized gravity OD model, deterministic `1,000` synthetic shipments with `seed=20261201`, and 95th-percentile load-factor capacity calibration at `65%` target utilization).
  - Created `tests/test_shipment_generator.py` and `scripts/generate_shipments.py`.
- **Phase 1b Executed & Verified (2026-12-04):**
  - `scripts/generate_shipments.py` completed in `0.27s`, saving `data/processed/study_region/{hubs.csv, corridors.csv, shipments.csv, study_region_summary.json}`.
  - **Verified study-region demand metrics:** `1,000` shipments (`seed=20261201`), `179` multimodal (`17.9%`), `314` cross-border (`31.4%`), all 5 modes active (`1,642` maritime, `1,127` road, `92` rail, `49` air, `9` IWW legs), `561` corridors with baseline flow (`max_active_corridor_p95_util = 0.65`), `23` active transfer hubs, total planned base cost `$4,588,444.93`.
- **Phase 1 Status:** **100% COMPLETE.**
- **Phase 1 Commit & Claude Report (2026-12-04):**
  - Committed Phase 1 cleanly (`d5004b8`: `Phase 1: Freeze config, build multimodal network and shipment generator`).
  - Wrote factual Phase 1 report for Claude in `REPORTS/Claude/phase1_report_for_claude.md`.
- **Phase 2 Implemented (2026-12-04):**
  - Created `ariadne/disruption.py` (`Disruption`, `DelaySeverityModel` ML-1 with log-normal/Weibull MLE fitting + held-out KS/pinball validation + parametric fallback, `build_scripted_scenarios`, `sample_random_disruptions`).
  - Created `ariadne/cascade.py` (deterministic time-stepped BPR congestion + hub transfer queue cascade engine with `route_overrides` / `infeasible_ids` hooks for Phase 3).
  - Created `tests/test_cascade.py` (acceptance tests T1, T2, T3, T5, ML-1 validation, and 1,000-shipment study-region integration test) and `scripts/run_cascade_smoke.py`.
- **Phase 2 Executed & Verified (2026-12-05):**
  - `pytest -v tests/`: **14/14 PASSED** (`33.84s`), including T1, T2, T3, T5, ML-1 validation, and study-region integration.
  - `scripts/run_cascade_smoke.py` completed 4 scripted scenarios in `0.66s` on CPU:
    - Baseline (zero disruption): `996/1000` delivered, `5` late.
    - `SCRIPT_SEAPORT_CLOSURE_48H` (`node:port_733`): `48` ETAs changed, `27` late, `895.0` delay-h, `8` secondary overloaded edges, `5` hops.
    - `SCRIPT_MARITIME_CORRIDOR_72H` (`edge:port_115|port_733|maritime`): `64` ETAs changed, `56` late, `6,757.0` delay-h, `4` secondary overloaded edges, `5` hops.
    - `SCRIPT_ROAD_CAPACITY_CUT_36H`: `4` ETAs changed, `5` late, `11.0` delay-h.
    - `SCRIPT_RAIL_OUTAGE_48H`: `2` ETAs changed, `6` late, `24.0` delay-h.
- **Phase 2 Status:** **100% COMPLETE.**
- **Phase 3 Implemented (2026-12-05):**
  - Created `ariadne/verifier.py` (automated route & cost verification checks V1–V6).
  - Created `ariadne/cost_engine.py` (config-driven itemised cost engine across `low / base / high` tiers + net saving vs. `P0`).
  - Created `ariadne/rerouter.py` (policies `P0` baseline wait, `P1` greedy shortest alternative, and `P2` capacity-aware deadline-slack sequential rerouting with live time-indexed ledger guaranteeing T4).
  - Created `ariadne/sensitivity.py` (capacity scale & BPR congestion parameter sweeps).
  - Created `tests/test_phase3.py` (acceptance tests T4, T6, T7 mutation tests for V1–V6, and study-region integration) and `scripts/run_phase3_eval.py`.
- **Phase 3 Executed & Verified (2026-12-05):**
  - `pytest -v tests/`: **18/18 PASSED** (`8.92s`) — all acceptance tests **T1–T7** passing!
  - `scripts/run_phase3_eval.py` completed in `9.21s`, saving `data/processed/phase3/{scripted_policy_comparison.csv, sensitivity_sweep.csv}`.
  - **Key verified findings (no post-hoc tuning):**
    - `SCRIPT_MARITIME_CORRIDOR_72H` (base): `P0` = `56` late / `6,757.0 h` delay; `P1` = `8` late / `79.5 h` delay (saves `$265.9k` base); `P2` = `7` late / `53.2 h` delay / `3` secondary overloads (saves `$125.9k–$523.4k` low–high, `$256.6k` base) — clear delay-vs-cost Pareto trade-off.
    - **Herding confirmed under `cap_low` (`0.7×`):** `P1` increases secondary overloaded edges from `16 -> 22` (`177.7 h` delay), whereas `P2` cuts delay to `39.0 h` and reduces secondary overloads to `18`. Under `cap_high` (`1.3×`), `P1` and `P2` converge (`64.7 h`, `0` overloads).
    - `SCRIPT_SEAPORT_CLOSURE_48H`: `P1`/`P2` cut delay `895.0 h -> 30.2 h` (`27 -> 11` late) and explicitly flag `6` infeasible shipments originating/terminating at closed `port_733`.
- **Phase 3 Status:** **100% COMPLETE.**
- **Phase 4 Implemented (2026-12-05):**
  - Created `ariadne/evaluation.py` (`run_backtest_suite` over scripted + 30 seeded ML-1 random scenarios, `rank_network_bottlenecks` with P0 vs P2 residual delay, `generate_study_figures` producing 4 Matplotlib PNGs, and `export_phase4_study` exporting CSV/JSON/Markdown report).
  - Created `scripts/run_phase4_study.py` and `tests/test_evaluation.py`; added `matplotlib` to `requirements.txt`.
- **Phase 4 Executed & Verified (2026-12-05):**
  - `pytest -v tests/`: **19/19 PASSED** (`11.58s`); guarded Matplotlib log-scale warning for zero-delay toy tests.
  - `scripts/run_phase4_study.py` completed in `45.2s`, saving all CSV/JSON/Markdown exports and 4 publication PNGs to `data/processed/phase4/`.
  - **Aggregate 34-scenario results (4 scripted + 30 ML-1 random, `0` P2 capacity violations):**
    - `P0`: `7.74` mean late, `258.41 h` mean delay, `4.21` mean secondary overloads.
    - `P1`: `5.50` mean late, `6.62 h` mean delay (`-97.4%`), `4.00` overloads, mean net saving `+$3,860` (`+$1,808–$8,247` low–high).
    - `P2`: `5.56` mean late, `5.56 h` mean delay (`-97.8%`, lowest), `3.91` overloads (lowest), mean net saving `+$1,127` (`+$449–$2,537` low–high), strictly lower delay than `P1` on `4` affected scenarios.
  - **Top 3 Bottlenecks (48h closure):** Sfax (TUN, `895.0 h -> 30.25 h`), Tangier-Mediterranean (MAR, `816.5 h -> 79.6 h`), Oran (DZA, `656.7 h -> 0.0 h`); highest residual delay: Alger (DZA, `130.1 h`); highest local captivity: Alexandria (EGY, `12` infeasible).
- **Phase 4 Status:** **100% COMPLETE.**
- **Pre-Phase-5 Cleanup & Report Consolidation (2026-12-05):**
  - Removed obsolete/superseded files: `REPORTS/AGENT/phase0c_handoff.md`, empty `REPORTS/Artifacts/AfTS-Db_v3_Phase0c/results/`, `config/.gitkeep`, `scripts/.gitkeep`, and the 4 superseded `.md` files under `REPORTS/Claude/`.
  - Consolidated `REPORTS/Claude/` to a single facts-only report: `REPORTS/Claude/ariadne_progress_and_results.txt`.
  - Consolidated `REPORTS/AGENT/` to strictly `INSTRUCTION.md` and `session_log.md`.
  - Updated `REPORTS/User/user_report.md` and added a dedicated `Results (Ph 2–4)` nav-bar page to `REPORTS/User/user_report.html`.
- **Phase 5 Interactive Web Dashboard Completed (2026-12-05):**
  - Integrated Google Stitch UI (`app/static/index.html`, `docs/DESIGN.md`) with live FastAPI backend (`app/server.py`) serving `/` and 8 live `/api/*` endpoints over the real 111-hub / 1,000-shipment study region.
  - Added full-width layout, floating toggleable Disruption Parameters drawer, 100% offline proportional Natural Earth SVG map with scroll-zoom/drag-pan (`Zoom to Route` / `Full Region`), hover highlighting for hubs & corridors, live hub-name badge on selection, purple dashed pre-cascade route vs. green/orange active path, Expected vs. Actual & Cost charts, 15-run Backtest (`5 x P0/P1/P2`), and Top 10 Bottlenecks table.
  - Updated `tests/test_api.py` and `requirements.txt` (`fastapi`, `uvicorn`, `httpx`).
- **Phase 6 Stretch Components Implemented (2026-12-05):**
  - Created `ariadne/optimizer_p3.py` (Policy `P3` Google OR-Tools CBC/SCIP MILP global multi-shipment rerouting optimiser with strict time-indexed corridor & hub capacity constraints guaranteeing T4).
  - Created `ariadne/surrogate_ml2.py` (`ML-2` scikit-learn `GradientBoostingRegressor` trained on `log1p(delay)` across leakage-free disruption features with held-out `R²`, `MAE`, `RMSE`, Spearman rank, and speedup evaluation).
  - Created `ariadne/cascade_lab.py` (Controlled Multi-OD Single-Point Cascade Stress-Test Lab separating Primary Choke-Point Impact vs. Secondary Background Spillover across `P0`, `P1`, `P2`, and `P3`).
  - Created `tests/test_phase6.py` and `scripts/run_phase6_stretch.py`; added `ortools` and `scikit-learn` to `requirements.txt`.
- **Phase 6 Executed & Verified (2026-12-05):**
  - `pytest -v tests/`: **23/23 PASSED** (`16.15s`), covering Phases 1–6 (T1–T7, API, P3 MILP, ML-2, Cascade Lab).
  - `scripts/run_phase6_stretch.py` completed in `25.4s`, saving outputs to `data/processed/phase6/`.
  - **`P3` OR-Tools MILP (`OPTIMAL` on all scenarios, `0` capacity violations):** matches `P2` identically (`0.0%` gap) on `SCRIPT_MARITIME_CORRIDOR_72H` (`53.2 h`, `+$256.6k` saving) and beats `P2` on `SCRIPT_RAIL_OUTAGE_48H` (`+$850` vs `-$319`).
  - **Multi-OD Single-Point Cascade Lab (`20` origins -> `17` dests on `port_115|port_733|maritime` + `40` background):** `P0` = `3,820.7 h` (`6` overloads); `P1` = `55.8 h` (`2` secondary spillover delayed, `8` overloads — herding); `P2` = `33.4 h` (`5` overloads, `$999.3k`); `P3` (`OPTIMAL` in `0.25s`) = `32.4 h` (`5` overloads, `$994.5k`, `+$369.0k` vs `P0`). `P2` is within `0.5%` of global MILP optimality.
  - **`ML-2` Surrogate (90 train / 30 test):** `MAE = 1.10 h`, `RMSE = 3.67 h`, `Spearman = 0.6136`, `R² = 0.1469`, **`12,155×` speedup** (`0.0116 ms` vs `140.5 ms`); top features: `duration_h` (`43.1%`), `baseline_tonnes_in_window` (`28.6%`), `baseline_shipments_in_window` (`12.4%`).
- **Final Polish & Viva Readiness (2026-12-05):**
  - Fixed live simulator auto-selection of rerouted hub-detour shipments (`app/server.py`, `app/static/index.html`) so toggling `P0/P1/P2` or clicking Run Simulation immediately displays the purple original route vs. green/orange new route.
  - Removed `REPORTS/Claude/` folder and superseded files.
  - Upgraded `REPORTS/User/user_report.html` with full Phase 0–6 coverage, dedicated **`ML Models & Checks`** page, and dedicated **`Professor Guide`** page (10 concise topic cards for viva presentation).
  - Updated `README.md` with complete status, Quick Start commands, and confirmed Phase 1–6 results.
- **Project Status:** **ALL PHASES (0–6) 100% COMPLETE & VIVA-READY.**
