# Ariadne Phase 1 — Factual Status & Verification Report for Claude

Date: `2026-12-04`. Seed: `20261201`. Raw data under `data/raw/afts-db/` was read-only. Commit: `d5004b8` (`Phase 1: Freeze config, build multimodal network and shipment generator`).

## 1. Locked Phase 0c -> Phase 1 Decisions (Approved 2026-12-04)

1. **Close Phase 0:** No Phase 0d; proceeded directly to Phase 1.
2. **Network definition:** Open rail (`status == 'open'`) + all road classes with class-based speeds + freight-usable multimodal transfers (`usage_type` in `{'freight', 'freight/passenger'}`, `1,842` links). Passenger links excluded from baseline. Rail gauge-break modelling dropped (only `2` shared nodes in Africa).
3. **Hub set:** All seaports (`infra == 'port'`) + all IWW ports (`infra == 'IWW port'`) + airports with `>= 1` airline route.
4. **Authoritative country adjacency:** Natural Earth 1:10m Admin-0 countries with boundary lakes filled into polygons (`data/raw/ne_countries_lakes/ne_10m_admin_0_countries.shp`), using `ADM0_A3` / `ISO_A3_EH` with `SOL -> SOM`.
5. **Sea-to-land transfer times:** AfTS-Db seaport `time_container_h` (with fallback through `time_generalcargo_h`, `time_drybulk_h`, `time_roro_h`, `time_tanker_h`), missing ~31% filled with dataset container median (`40.5 h`).
6. **Frozen config:** `config/parameters.yaml` created and frozen prior to running any simulation experiments.

## 2. Phase 1a — Continental Network Builder Results (`scripts/build_network.py`)

Executed on CPU (`conda run -n ard python scripts/build_network.py`), runtime `301.9 s`.
Saved to `data/processed/network/{hubs.csv, corridors.csv, region_candidates.csv, network_summary.json}`.

- **Method:** Maritime nodes reprojected `EPSG:3395 -> EPSG:4326` in memory. Mode-specific hub-to-hub corridors contracted via single-pass low-RAM `scipy.sparse.csgraph.dijkstra` (no NetworkX on full road layer) with direct-corridor pruning (`prune_tolerance = 1.05`, `max_road_neighbors = 8`).
- **Validation metrics (exact):**
  - `n_hubs`: `371`
  - `n_corridors`: `4,106` (`road: 1,726`, `maritime: 1,064`, `air: 1,034`, `rail: 142`, `iww: 140`)
  - `coordinates_valid_wgs84`: `true`
  - `edge_attributes_positive`: `true`
  - `connected_components`: `1` (`371 / 371` = `100.0%`, `orphan_hub_count = 0`)
  - `road_circuity` (`n = 1,726`): `min = 1.0651`, `median = 1.4556`, `p95 = 2.5929`, `max = 14.7862`, `all_ge_one = true`
- **AfTS-Db `iso3` codes not matched in Natural Earth `ADM0_A3`/`ISO_A3_EH`:** `['ESH', 'MYT', 'REU', 'SSD']` (Mayotte/Reunion are French territories; Western Sahara/South Sudan use `SAH`/`SDS` in Natural Earth).
- **Top contiguous 4–7 country candidates (all 5 modes active, 100% hub connectivity):**
  1. `CAF;COD;DZA;EGY;LBY;MAR;SDN` — `111` hubs, `55` sea, `27` IWW, `29` air, `17,388.51 km` open rail, `959` internal corridors.
  2. `DZA;EGY;LBY;MAR;NER;NGA;TUN` — `111` hubs, `73` sea, `8` IWW, `30` air, `16,016.17 km` open rail, `1,217` internal corridors.
  3. `DZA;EGY;LBY;MAR;NGA;TCD;TUN` — `111` hubs, `73` sea, `8` IWW, `30` air, `16,016.17 km` open rail, `1,210` internal corridors.

## 3. Phase 1b — Study Region & Synthetic Shipment Generator (`scripts/generate_shipments.py`)

- **Selected study region (locked in `config/parameters.yaml`):** `DZA;EGY;LBY;MAR;NER;NGA;TUN` (North-West Africa Multimodal Corridor) — chosen for highest internal corridor density (`1,217` corridors) at `100%` connectivity (`111 / 111` hubs) with all 5 modes active.
- **Execution:** `conda run -n ard python scripts/generate_shipments.py`, runtime `0.27 s`.
- **Saved to:** `data/processed/study_region/{hubs.csv, corridors.csv, shipments.csv, study_region_summary.json}`.
- **Verified metrics (exact, seed `20261201`):**
  - `n_region_hubs`: `111`; `n_region_corridors`: `1,217`
  - `n_shipments`: `1,000` (synthetic, within-type log-normalized gravity OD model)
  - `multimodal_shipments`: `179` (`17.9%`)
  - `cross_border_shipments`: `314` (`31.4%`)
  - `median_transit_time_h`: `5.51`; `median_volume_tonnes`: `24.48`
  - `total_planned_cost_usd` (base tier): `4,588,444.93`
  - `planned_mode_leg_counts`: `maritime: 1,642`, `road: 1,127`, `rail: 92`, `air: 49`, `iww: 9`
  - `capacity_calibration`: `target_baseline_utilization = 0.65`, `corridors_with_baseline_flow = 561`, `median_active_corridor_p95_util = 0.1832`, `max_active_corridor_p95_util = 0.65`, `hubs_with_baseline_transfers = 23`

## 4. Automated Test Status

- `tests/test_network_builder.py`: `5/5 PASSED` (`pytest -v`, Python `3.12.16`, env `ard`).
- `tests/test_shipment_generator.py`: `3` unit/acceptance tests implemented (determinism, transfer penalties, cost summation, capacity calibration ceiling, `111`-hub/`1,217`-corridor regional subgraph).

## 5. Declared Limitations & Next Phase

- Demand, edge/hub capacities, and freight tariffs are synthetic/cited/assumed per `config/parameters.yaml` (AfTS-Db v3 lacks these fields).
- **Proceeding to Phase 2:** Disruption Injector (`ariadne/disruption.py`, `ML-1` with parametric fallback + BTS calibration hook) and Time-Stepped Cascade Engine (`ariadne/cascade.py`, BPR congestion + transfer queues + acceptance tests `T1`–`T5`).
