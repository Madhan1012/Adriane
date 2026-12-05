<aside>
✅

**Status: Complete (Phases 0–6 built, tested, and verified — 23/23 `pytest` tests passing).** All core modules (`ariadne/`), frozen configuration (`config/parameters.yaml`), backtest/bottleneck evaluation (`data/processed/phase4/`), interactive offline-map web dashboard (`app/server.py`, `app/static/index.html`), and stretch components (`P3` OR-Tools MILP, `ML-2` surrogate, Multi-OD Cascade Lab) are implemented and verified. Every number marked *assumed* is a scenario input, not a measured fact.

</aside>

## Quick Start (Conda env: `ard`)

```bash
# 1. Install dependencies
conda run -n ard python -m pip install -r requirements.txt

# 2. Run full automated verification suite (23 tests: T1–T7, API, P3 MILP, ML-2, Cascade Lab)
conda run -n ard pytest -v tests/

# 3. Rebuild processed datasets & study reports (optional — already generated under data/processed/)
conda run -n ard python scripts/build_network.py
conda run -n ard python scripts/generate_shipments.py
conda run -n ard python scripts/run_phase4_study.py
conda run -n ard python scripts/run_phase6_stretch.py

# 4. Launch the interactive Ariadne Digital Twin Dashboard (http://127.0.0.1:8000)
conda run -n ard uvicorn app.server:app --reload --port 8000
```

## Confirmed Results Summary (North–West Africa Corridor, Seed `20261201`)

- **Network (Phase 1a/1b):** `371` continental hubs (`4,106` corridors, 100% connected, road circuity median `1.4556`) → locked 7-country study region (`DZA, EGY, LBY, MAR, NER, NGA, TUN`): `111` hubs, `1,217` corridors across all 5 modes, `1,000` synthetic shipments (`17.9%` multimodal), capacities calibrated to `65%` baseline utilization.
- **34-Scenario Backtest (Phase 4):** Mean delay cut from `258.41 h` (`P0`) to `6.62 h` (`P1`, `-97.4%`) and **`5.56 h` (`P2`, `-97.8%`, lowest delay & overloads, `0` capacity violations)**.
- **Herding Confirmed (`cap_low = 0.7×`):** `P1` increases secondary overloaded edges `16 → 22` (`177.7 h` delay); `P2` suppresses herding (`18` overloads, `39.0 h` delay).
- **Top Bottlenecks (48 h closure):** Sfax (`895.0 h → 30.3 h`), Tangier-Mediterranean (`816.5 h → 79.6 h`), Oran (`656.7 h → 0.0 h`).
- **Phase 6 Stretch (`P3` OR-Tools MILP & `ML-2` Surrogate):** `P3` reaches `OPTIMAL` on all scenarios with `0` capacity violations (`P2` achieves `0.0%` gap on `SCRIPT_MARITIME_CORRIDOR_72H` and `~0.5%` gap on the Multi-OD Cascade Lab); `ML-2` achieves **`12,155×` speedup** (`0.0116 ms` vs. `140.5 ms`, held-out `MAE = 1.10 h`, `Spearman = 0.6136`).
- **User & Viva Report:** Open `REPORTS/User/user_report.html` for the interactive 7-page progress, ML verification, and Professor/Viva presentation guide.

## 1. The project in one paragraph

Ariadne is a **reactive, simulation-based mini digital twin of a multimodal transport network** (road, rail, air, sea, inland waterway). A delay or closure is injected at a node or edge. The twin simulates how that disruption **cascades** onto other shipments through shared capacity, then **reroutes** affected shipments, **verifies** each alternative automatically, and produces an **itemised cost breakdown** compared against doing nothing. It is not a forecasting model: the delay is given, not predicted. It runs on CPU on one machine. Machine learning is a small calibrated component, not the core.

**Pipeline:** delay reported → cascade simulation → rerouting → verification → cost breakdown.

## 2. Honest naming note

A true digital twin stays synchronised with a live physical system. Ariadne has no live feed; shipments are synthetic and the network comes from open datasets. The defensible name is **"simulation-based digital twin prototype"** (a virtual network model with perturbable state and decision support). In the report, state the lack of live synchronisation as a limitation, not a footnote.

## 3. What it does

| Step | Input | Output |
| --- | --- | --- |
| 1. Build network | Open multimodal datasets | Hub graph with mode, length, speed, capacity, transfer links |
| 2. Generate shipments | Hub weights, gravity model | 500–2,000 synthetic shipments with origin, destination, ready time, deadline, planned route |
| 3. Inject disruption | Node or edge, start, duration, severity | Disrupted state (full closure or capacity cut) |
| 4. Simulate cascade | Disrupted state plus shipment load | Per-shipment new ETA, overloaded edges, spillover size and depth |
| 5. Reroute and verify | Policies P0–P3, checks V1–V6 | Verified alternative routes or flagged infeasible shipments |
| 6. Cost | Routes, delays, parameter table | Itemised cost per shipment and total, low / base / high range |

## 4. What you can expect, and what you cannot claim

**Expected outputs**

- An interactive scenario: pick a disruption, see affected shipments, spillover, chosen reroutes, and a cost table on a map.
- A bottleneck ranking: which nodes and edges, when disrupted, hurt the network most.
- A policy comparison: do nothing vs greedy vs capacity-aware vs optional optimiser, on a delay-versus-cost Pareto plot.
- A sensitivity analysis: how conclusions change when capacity and cost parameters change.

**Claims you can defend**

- Under the stated assumptions, policy X reduces late shipments and/or total cost versus doing nothing.
- Greedy independent rerouting can *worsen* the cascade (herding onto the same alternative). This is a likely and publishable observation, and it is reported either way.
- Conclusions are robust, or not, across parameter ranges.

**Claims you cannot make**

- That cost numbers equal real freight prices.
- That simulated cascades match a real historical event (no ground truth exists in the data).
- That the system predicts delays.
- That it is a live-synchronised digital twin.

## 5. Architecture

The architecture diagram is in Canva (design titled **"Project Major: Reactive Mini Digital Twin for Multimodal Transport Disruption"** in your Canva account; it still carries the old project name and must be renamed to Ariadne). Textual version:

```
Free data  ->  Network Builder  ->  Twin State  ->  Disruption Injector  ->  Cascade Engine  ->  Reroute + Verify  ->  Cost Engine  ->  Dashboard / Reports
                                      (graph +          (+ ML-1 severity)       (congestion,         (P0-P3, V1-V6)          (low/base/high)
                                      synthetic                                  queues, spillover)         ^
                                      shipments)                                        ^------ rerouted load ------+
```

| Module | Technology (all free) | Why this choice |
| --- | --- | --- |
| Network Builder | Python, GeoPandas, NetworkX (or igraph) | Standard graph tooling; igraph if NetworkX is too slow on the abstracted graph |
| Shipment Generator | NumPy, gravity model | No shipment data is public; demand must be synthetic and declared as such |
| Disruption Injector | Python plus ML-1 (SciPy, optional LightGBM) | Realistic delay lengths instead of arbitrary numbers |
| Cascade Engine | Plain time-stepped Python loop (SimPy only if event-driven is needed) | Simple, testable, deterministic with a seed |
| Reroute and Verify | NetworkX k-shortest paths; OR-Tools (Apache 2.0) for optional P3 | Textbook algorithms, explainable, no training needed |
| Cost Engine | Python, config-driven | Every parameter visible and sweepable |
| Sensitivity | SALib (or simple Latin hypercube in NumPy) | Shows how fragile conclusions are |
| Dashboard | Streamlit, Folium or Plotly | Fast demo UI, free |
| Tests | pytest | Acceptance tests per module; OpenCode implements against them |

## 6. Technical detail per module

### 6.1 Network Builder

- Load the detailed multimodal network (road, rail, air, maritime, inland waterway) and its intermodal connections.
- **Abstract to a hub graph.** The raw road network has on the order of a million kilometres, which is unusable for simulation. Select 50–200 hubs (major airports, ports, rail terminals, large cities). For each mode, precompute shortest paths between hub pairs on the detailed network and store them as **corridor edges** with length, free-flow speed, and mode.
- Add **transfer links** at hubs that genuinely support more than one mode, each with a transfer time and fee (assumed parameters).
- Output: a directed multigraph with node attributes (type, supported modes, throughput) and edge attributes (mode, length_km, speed_kmh, capacity, cost_rate).
- Validation: graph is connected for the chosen hubs, no orphan nodes, unit sanity checks.

### 6.2 Shipment Generator

- Origin–destination pairs sampled with a **gravity model**: demand between two hubs proportional to the product of their weights (from airport/port statistics) divided by distance.
- Each shipment gets ready time, volume, value, and a deadline (planned transit time plus slack).
- Planned route: fastest or cheapest on a generalised cost `w_time * time + w_cost * cost`.
- Declared limitation: synthetic demand, not observed demand.

### 6.3 Disruption Injector

- Types: node outage, edge outage, capacity reduction (multiplier between 0 and 1).
- Parameters: location, start time, duration, severity. Chosen randomly (seeded) or from scripted scenarios.
- Duration and severity are sampled from the **ML-1 delay-severity model** (see section 7).
- Optional: Open-Meteo weather lookups to anchor scenario narratives (for example a storm period at a port), clearly labelled as scenario realism, not causal modelling.

### 6.4 Cascade Engine

- Time-stepped loop (step size 1 h or 6 h, configurable).
- Edge travel time under load uses the standard BPR congestion function: `t = t0 * (1 + 0.15 * (flow/capacity)^4)`, with parameters configurable.
- Transfer nodes behave as queues with a service rate; overflow waits.
- Shipments blocked by the disruption either wait or are passed to the rerouting module at decision times.
- Rerouted load is added to alternative edges; congestion recomputed; repeat until the time horizon ends.
- Cascade metrics: number of shipments whose ETA changed, number of overloaded secondary edges, cascade depth (hops and hours from the disruption), total delay-hours.

### 6.5 Reroute and Verify

| Policy | Behaviour | Purpose |
| --- | --- | --- |
| P0 | Do nothing (wait for the disruption to clear) | Baseline |
| P1 | Each shipment independently takes its shortest alternative | Shows herding effect |
| P2 | Capacity-aware sequential assignment, ordered by deadline slack | Main proposed policy |
| P3 (optional) | Min-cost flow or small MILP with OR-Tools | Quality ceiling, only if time allows |

Every proposed alternative must pass automatic checks:

- **V1** avoids the disrupted element during its active window.
- **V2** is connected end to end.
- **V3** every mode change happens at a valid transfer node.
- **V4** no edge or node exceeds capacity at the time it is used.
- **V5** arrival is within the deadline, or the shortfall is reported.
- **V6** cost components sum to the reported total.

Shipments with no valid alternative are flagged infeasible, not silently dropped.

### 6.6 Cost Engine

Per shipment:

```
total = linehaul + transfer_handling + delay_holding + expedite_premium + sla_penalty
linehaul          = sum over edges ( length_km * rate[mode] * volume )
transfer_handling = sum over transfers ( fee[hub, mode_pair] * volume )
delay_holding     = delay_days * holding_rate * shipment_value
expedite_premium  = premium[mode_upgrade] * volume   (only if a faster mode is chosen)
sla_penalty       = max(0, lateness_days) * penalty_rate * shipment_value
```

Reported as **net saving versus P0**, with a **low / base / high** range from the parameter sweep. A single point estimate would imply precision the data cannot support.

### 6.7 Dashboard and Reports

- Built last, after reports and terminal output. Streamlit app: scenario picker, map with disruption, affected shipments and reroutes, cost table, policy comparison.
- Exportable scenario report (tables and figures) for the final project document.

## 7. Role of machine learning

**Frank summary:** the core of Ariadne is graph algorithms and simulation. Machine learning is a small calibrated component. If ML were removed entirely, the twin would still work with a parametric delay distribution.

| ID | Component | Status | Detail |
| --- | --- | --- | --- |
| ML-1 | Delay-severity model | **Included** | Fit delay duration and severity distributions on real delay records (BTS on-time data, with cause categories). Candidates: log-normal or Weibull fit, empirical resampling, optional LightGBM quantile regression conditioned on cause and time features. Validate on a held-out year (KS test, pinball loss). Used by the Disruption Injector to sample realistic durations. **Limitation:** the real data is airline data; non-air modes use assumed scaling multipliers, which must be declared. |
| ML-2 | Cascade surrogate | **Optional stretch** | Gradient-boosted regressor trained on simulator outputs to predict total cascade delay from disruption features, giving instant what-if answers. Evaluated against the simulator itself. Build only after the core passes all acceptance tests. |

Not used: deep learning, graph neural networks, attention models, GPUs. The previous experiment (PallasNet) showed no exploitable spatial signal in the available graph and a mostly-zero target; that is the reason forecasting was dropped in favour of this reactive design.

## 8. Datasets (free only)

All licences and attribute schemas are **to be verified in Phase 0** before any code depends on them.

| Dataset | Used for | Notes |
| --- | --- | --- |
| **AfTS-Db v3** (Zenodo, DOI 10.5281/zenodo.17861120), licence **CC BY 4.0** | **Confirmed primary network.** Ships a ready-made multimodal file (africa_multimodal.gpkg, 2.4 MB) plus airport, maritime, inland-waterway, rail and road layers (roads are 1.6 GB, optional) and a METADATA.xlsx | Includes estimated annual airport and port statistics (gravity-model weights). Corridor and rail cost CSVs exist but may be infrastructure cost tables, **not freight tariffs**; confirm in METADATA.xlsx. Capacity attributes unconfirmed; if absent, capacity is assumed. v3 is the latest version found; pin v3 and cite it. Nodes metadata confirms port capacity and turnaround-time fields; edges metadata still to be checked in Phase 0 |
| OpenStreetMap extracts (road, rail), OpenFlights routes, OurAirports, NGA World Port Index | Fallback or alternative region network | Open licences with attribution requirements (OSM is ODbL) |
| US Freight Transload Facilities dataset (ORNL / USACE-ERDC), optional | Mode-transfer nodes if a US variant is chosen | Published for research, not exhaustive |
| BTS Airline On-Time Performance (US DOT) | ML-1 delay severity calibration | Free public data; air-only, see limitation in section 7 |
| Natural Earth admin-0 country boundaries (public domain) | Authoritative land-border adjacency for region definition | Added 2026-12-02. Use ADM0_A3 or ISO_A3_EH (ISO_A3 is -99 for some countries); map Somaliland to SOM; report any AfTS-Db iso3 code not found |
| Published cost and speed ranges (for example ITF-OECD, World Bank logistics indicators) | Cost and speed parameter table | Values pulled and **cited** in Phase 0; none invented. Anything not found is marked *assumed* |
| Synthetic shipments | Demand | Generated by the project; declared synthetic |

Explicitly not used: DataCo Smart Supply Chain (no network, costs, or capacities) and any paid or restricted dataset.

<aside>
📋

**Phase 0c findings (2026-12-01).** Restricting roads to secondary and above drops hubs in the largest component from 464/470 to 373/470 and reachable hub pairs from 97.5% to 62.9%; all 97 stranded hubs are airports (likely those with no airline route, to be confirmed). Hubs mostly attach to the road network through local roads, so local roads are kept as access links with class-based speeds instead of being deleted. Freight-usable transfer links (1,842) touch 467/470 hubs. Seaport turnaround-time and capacity fields are about 69% populated (medians: container 40 h, general cargo 48 h, tanker 38 h, dry bulk 94 h, roro 26 h); vessel_count_total is 100% populated. Airline routes are stored in both directions (97.7% reciprocal). Rail gauge breaks occur at only 2 shared nodes, so gauge modelling is dropped. **Rejected 0c outputs:** the top region groups (non-contiguous; the edge-derived adjacency table has 317 country pairs, which looks far too many for Africa's land borders and the enumeration was capped at 1M) and the circuity check (1 of 5 ratios above 2.0, run only on lake ports on a fragmented graph). **Confirmed decisions (approved 2026-12-04):** no more Phase 0 rounds; network = open rail + all road classes with class-based speeds + freight-usable transfers (passenger links as a sensitivity run); hubs = seaports + inland ports + airports with at least one route; region chosen after the builder runs, using free Natural Earth boundaries (`data/raw/ne_countries/`) for adjacency; port turnaround fields (`time_*_h`) used as sea-to-land transfer times with documented fill for missing values.

</aside>

<aside>
📋

**Phase 0b findings (2026-12-01).** All 8,435 multimodal endpoints resolve to nodes in the mode layers. The assembled all-links graph has 97.7% of nodes in one component and 98.7% of hubs (464 of 470) inside it, but this figure is **optimistic for freight**: it includes disused or abandoned rail, passenger-only transfer links (6,816 of 8,658 are passenger-only) and every road class. Transfer links are all modelled and have near-zero length, so transfer time and cost are assumed (port turnaround fields may help). Road class (`tag_highway`) exists, but road maxspeed is populated for only 8.6% of sampled edges and rail speed for 2.2%, so speeds come from a class-based default table. Cost CSVs are capital and O&M tables with undocumented units, not freight rates. Compute is feasible: single-source road Dijkstra takes about 0.34 s and 1.1 GiB RAM on the full road graph. The sub-region result from 0b was rejected (the groups were not geographically contiguous). Phase 0c re-checks connectivity with freight-realistic filters and defines regions by land borders only.

</aside>

<aside>
📋

**Phase 0 findings (2026-12-01, from OpenCode's inspection of AfTS-Db v3).** All 10 files present, all checksums match. The multimodal file has **edges only** (8,658 transfer links, all modelled, no nodes layer). **Edge capacity: absent.** **Freight costs: absent** (the two cost CSVs hold capital, O&M and investment values). Speeds are sparse (rail speed fields; road maxspeed on a small part of the sample). Lengths exist with units (airline routes have none). Port capacity and vessel counts, and airport seat counts, exist as node-level weights. No shipment demand and no cascade ground truth. Maritime nodes (EPSG:3395) and edges (EPSG:4326) use different CRSs. The road layer has about 2.1M nodes and 2.2M edges. 17 data-quality flags recorded. **Consequence:** capacity, cost and demand are all assumed parameters, so conclusions are about relative policy comparison and sensitivity, not absolute magnitudes. Phase 0b (connectivity, country coverage, road class and speed, cost join, compute benchmark) is required before the spec is frozen.

</aside>

## 9. APIs and tooling (free only)

**The core system needs no API.** It runs offline on downloaded data.

| Item | Use | Required? | Caveat |
| --- | --- | --- | --- |
| Open-Meteo API | Weather context for scenario realism | Optional | Free for non-commercial use, no key; check current terms |
| Nominatim (OSM geocoding) | Place-name search in the dashboard | Optional | Strict rate limit and usage policy; cache results |
| OSM or similar map tiles | Dashboard base map | Optional | Attribution required; respect tile usage policy |
| Python libraries: NetworkX / igraph, GeoPandas, NumPy, SciPy, SimPy, OR-Tools, LightGBM, scikit-learn, SALib, Streamlit, Folium / Plotly, pytest | All computation, ML, UI, tests | Yes | All open-source |

No paid APIs, no paid LLM calls at runtime.

## 10. Parameter table (single config file)

Frozen before tuning begins. Values come from cited sources or are labelled *assumed*.

| Parameter group | Examples | Source rule |
| --- | --- | --- |
| Speeds | Free-flow speed per mode | Cited or assumed |
| Capacities | Edge and hub throughput | Dataset attribute if present, else assumed |
| Costs | Rate per tonne-km per mode, transfer fee, expedite premium | Cited range, low / base / high |
| Time | Transfer time, step size, horizon | Assumed |
| Congestion | BPR alpha and beta | Standard defaults, swept |
| Business | Holding rate, SLA penalty rate, deadline slack | Assumed, swept |
| Scale | Number of hubs, shipments, scenarios, seeds | Fixed per experiment |

## 11. Evaluation and acceptance criteria

<aside>
🔎

**What "backtest" means in this project.** There is no historical record of real cascades in the data, so the simulator cannot be backtested against real outcomes. "Backtest-style" here means: (1) replaying a fixed library of scripted and seeded-random disruption scenarios and comparing policies P0–P2 on identical scenarios; (2) validating ML-1 on a held-out year of real delay data; (3) stress and sensitivity runs across parameter ranges. Reports must say this explicitly.

</aside>

**Unit and behaviour tests (pytest)**

- T1: zero disruption leads to zero change in ETA and cost versus the plan.
- T2: a longer or larger disruption never *reduces* total delay under P0.
- T3: conservation: every shipment ends delivered, held, or flagged infeasible.
- T4: no capacity violation after P2 (and P3).
- T5: identical results for identical seeds.
- T6: cost components sum to totals.
- T7: mutation test: deliberately broken routes are caught by V1–V5.

**Study metrics**

- Late shipments, total delay-hours, cascade size and depth.
- Total cost and net saving versus P0, with low / base / high range.
- Policy comparison P0 vs P1 vs P2 (vs P3), many random disruptions over multiple seeds.
- Sensitivity of rankings to capacity and cost parameters.

Success is defined as **reporting these results honestly**, not as proving P2 always wins.

## 12. Timeline (core about 4 weeks; dashboard and stretch afterwards)

| Phase | Duration | Deliverable |
| --- | --- | --- |
| 0. Data discovery | 3–4 days | Schema dump, licence check, region decision, parameter table with citations |
| 1. Network and shipments | Week 1 | Hub graph, validated connectivity, synthetic shipments, planned routes |
| 2. Disruption and cascade | Week 2 | Injector (including ML-1, with a parametric-distribution fallback), cascade engine, tests T1–T5 passing |
| 3. Reroute, verify, cost | Week 3 | Policies P0–P2, checks V1–V6, cost engine, sensitivity sweeps |
| 4. Reports and terminal results | Week 4 | Backtest-style scenario reports (see section 11), structured terminal output (CLI tables, JSON and CSV exports), final figures, written report |
| 5. Dashboard | After Phase 4 | Streamlit app built on the same exported results |
| 6. Stretch (only after the project is complete and time allows) | Time permitting | P3 OR-Tools optimiser, ML-2 cascade surrogate |

Data cleaning in Phase 0 and Phase 1 is where schedules usually slip.

## 13. Team workflow

| Who | Role |
| --- | --- |
| You | Own scope, freeze the parameter table and region choice, final decisions |
| This Claude account | Write specs, interfaces, acceptance tests; review results |
| Second Claude account | Independent reviewer: attack the spec and results before and after implementation |
| OpenCode (on-premise) | Implement, test, debug one module at a time against its acceptance tests; no cross-module edits |

Rules carried over from the PallasNet experience: change one thing at a time, confirm by running code, and never tune parameters after seeing results.

## 14. Risks and limitations

- **Capacity data may not exist** in the chosen dataset; capacities then become assumptions and conclusions must be shown robust to them.
- **Delay calibration is air-only**; other modes rely on assumed multipliers.
- **No ground truth for cascades**; validation is by behaviour tests, baselines, and sensitivity, not by matching a real event.
- **Scope creep** (global network, real-time feeds, neural models). Out of scope by decision.
- **Licence and attribution** obligations for OSM-derived and other open data.
- **Greedy rerouting may beat the proposed policy in some scenarios**; this is reported as found.

## 15. Decisions (resolved 2026-12-01)

- [x]  Region: **AfTS-Db (Africa)**. It is the only packaged, openly licensed (CC BY 4.0), already-integrated multimodal dataset found; the alternatives must be assembled from separate sources. Re-check attributes in Phase 0.
- [x]  P3 (OR-Tools optimiser) and ML-2 (surrogate) are **in the plan**, implemented only after the core project is complete and time allows (Phase 6).
- [x]  Delivery order: (1) reports with backtest-style scenario evaluation, (2) structured terminal results, (3) dashboard. Streamlit by default; a Node front end only if a custom UI is later required.
- [x]  Report naming: **"simulation-based digital twin prototype"**.
- [x]  Project name: **Ariadne** (the thread that finds the way out of the labyrinth, which is what rerouting does).

### Phase 0c → Phase 1 Decisions (resolved 2026-12-04)

- [x]  **Close Phase 0:** No Phase 0d; proceed directly to Phase 1.
- [x]  **Network definition:** Open rail (`status == 'open'`) + all road classes (with class-based free-flow speeds) + freight-usable transfers (`usage_type` in `{'freight', 'freight/passenger'}`, 1,842 links; passenger links kept only as an optional sensitivity run).
- [x]  **Hub set:** All seaports + all inland waterway (IWW) ports + airports with at least one airline route.
- [x]  **Study region selection:** Build the hub graph first, then choose the contiguous 4–7 country study region using Natural Earth Admin-0 boundaries (`data/raw/ne_countries/ne_10m_admin_0_countries.shp`, `ADM0_A3`/`ISO_A3_EH`, mapping Somaliland to `SOM`).
- [x]  **Sea-to-land transfer times:** Use AfTS-Db seaport `time_*_h` turnaround fields where present (~69%), with a documented fill rule for missing values (~31%).
