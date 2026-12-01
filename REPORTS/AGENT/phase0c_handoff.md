# Phase 0c handoff for the next OpenCode agent

Read this before touching the project. This handoff exists because the original machine could not reliably run the full Phase 0c pipeline. The target machine may have a GPU, but **these scripts are CPU/RAM/IO bound — no CUDA step is required**. Use the stronger machine for headroom, not for a GPU-specific code path.

## 1. Non-negotiable ground rules

- Project root: `/home/madhan/Projects/Ariadne`.
- Run commands with `conda run -n ard python ...` from the project root.
- `data/raw/afts-db/` is **read-only**. Do not clean, fix, overwrite, reproject, delete, or modify raw data. If a column looks wrong, read the correct existing column instead.
- Seed: **20261201** everywhere.
- Facts only. Write `UNKNOWN` when something is not determinable. Label any inference `INFERRED` and give the evidence.
- Produce exactly one answers file: `REPORTS/Claude/phase0c_answers.md`.
- Every YES/NO answer must state the literal criterion and the exact numbers used. Answer YES only if the criterion is literally met.
- Road graph variants must use `scipy.sparse` or `igraph`. **Do not use NetworkX for roads.**
- Hub set = all airports + maritime nodes with `infra='port'` + IWW nodes with `infra='IWW port'`.
- Freight-usable multimodal usage values = `freight` and `freight/passenger`; column = `usage_type`.
- Land contiguity uses **only** road/rail edges where `from_iso3 != to_iso3`. Ignore air, sea, IWW and multimodal for adjacency.
- Country-group enumeration: connected groups of 4–7 countries, cap `1,000,000`. The cap is intentional; report `capped = TRUE` if hit. Do not replace exact scoring with heuristics.
- Variant definitions:
  - V-A must reproduce Phase 0b.
  - V-B restricts rail to `status == 'open'` (also run `open` + `rehabilitation` as the second run).
  - V-C restricts multimodal to freight-usable usage.
  - V-D restricts roads to `{motorway, trunk, primary, secondary}` (also run with `tertiary` added).
- For 0c-5, the road-only V-D graph has **0 hub endpoints**, so finite hub-to-hub lengths were taken from the V-D land graph: open rail + restricted roads + freight-usable multimodal access links. Document this substitution.

## 2. Current repository state

- All 9 Phase 0c scripts exist in `REPORTS/Artifacts/AfTS-Db_v3_Phase0c/scripts/` and parse cleanly:
  `common.py`, `environment.py`, `graph_variants.py`, `regions.py`, `transfer_fields.py`, `edge_facts.py`, `unit_sanity.py`, `build_answers.py`, `run_all.py`.
- Generated Phase 0c artifacts were cleared at the user's request:
  - `REPORTS/Artifacts/AfTS-Db_v3_Phase0c/results/` is empty.
  - `REPORTS/Artifacts/AfTS-Db_v3_Phase0c/prepared_graph.npz` is absent.
- `REPORTS/Claude/phase0c_answers.md` has **not** been written.
- `regions.py` never completed its final multiprocessing scoring pass, so `regions_summary.json` and `top_connected_groups.csv` were never produced.
- `build_answers.py` was only syntax-checked; it was never executed.
- `.gitignore` now ignores Phase 0c generated results and `*.npz` under the Phase 0c artifact directory, but keeps scripts and this `REPORTS/AGENT/` handoff trackable.
- Phase 0 and Phase 0b result directories are still present locally and must remain available: `graph_variants.py` reads `REPORTS/Artifacts/AfTS-Db_v3_Phase0b/results/assembled_graph_summary.json` for the V-A reproduction check.

## 3. Required deliverable

Write `REPORTS/Claude/phase0c_answers.md` using these exact question numbers and wording:

1. Did V-A reproduce the 0b figures exactly? (State differences.)
2. In V-B (open rail only), is the largest-component fraction of nodes at least 90%? (State it.)
3. In V-C (freight-usable transfers), are at least 90% of hubs in the largest component? (State the count.)
4. In V-D (secondary-and-above roads), are at least 90% of hubs in the largest component? (State the count.) Which hubs are outside?
5. What fraction of hub pairs is mutually reachable in V-D? (Also with tertiary added.)
6. How many freight-usable transfer links exist, and how many hubs have at least one?
7. Is East Africa {KEN, UGA, TZA, RWA, BDI} land-contiguous per country_adjacency.csv, and are at least 90% of its hubs in its own largest component in V-D?
8. Same question for Southern Africa and for West Africa. (Two answers.)
9. Does any land-contiguous group of 4 to 7 countries contain at least 1 seaport, 1 IWW port, 1 airport and 500 km of open rail in V-D? (List the top three.)
10. For seaports, are time_*_h and capacity_*_tons non-null for more than 50% of seaports? (State both percentages.)
11. Are airline routes directed (reciprocal edges present for at least 90% of routes)?
12. Are the road shortest-path / great-circle ratios in 0c-5 between 1.0 and 2.0 for all 5 pairs? (List them.)
13. Is anything blocked or unfinished? (List exactly what and why.)

For Q4, list **every** hub outside the V-D largest component with id, name if any, country and hub type. For Q9, the top three must be computed from actual group metrics, not inferred from bounds.

## 4. Safe run order

Do **not** invoke `run_all.py` blindly on a weak machine. Run these one at a time from `/home/madhan/Projects/Ariadne`:

1. `conda run -n ard python REPORTS/Artifacts/AfTS-Db_v3_Phase0c/scripts/environment.py`
2. `conda run -n ard python REPORTS/Artifacts/AfTS-Db_v3_Phase0c/scripts/graph_variants.py` — regenerates `prepared_graph.npz` and all variant metrics, including `hubs_outside_vd.csv`.
3. `conda run -n ard python REPORTS/Artifacts/AfTS-Db_v3_Phase0c/scripts/regions.py` — heavy step; run alone. Produces `country_adjacency.csv`, `candidate_region_metrics.csv`, `regions_summary.json`, `top_connected_groups.csv`.
4. `conda run -n ard python REPORTS/Artifacts/AfTS-Db_v3_Phase0c/scripts/transfer_fields.py`
5. `conda run -n ard python REPORTS/Artifacts/AfTS-Db_v3_Phase0c/scripts/edge_facts.py`
6. `conda run -n ard python REPORTS/Artifacts/AfTS-Db_v3_Phase0c/scripts/unit_sanity.py`
7. `conda run -n ard python REPORTS/Artifacts/AfTS-Db_v3_Phase0c/scripts/build_answers.py`
8. Verify the final file, then stop.

Recorded environment: scipy `1.18.1`, pandas `3.1.2`, geopandas `1.2.0`, pyogrio `0.13.0`.

## 5. Retained reference values from the completed partial runs

Regenerate and compare these; do not blindly copy them into the final file.

| Item | Retained value |
| --- | --- |
| V-A nodes / components | `2,170,173` / `362` |
| V-A largest fraction | `0.9766456406931613` |
| V-A hubs | `464/470` |
| V-A hub pairs | `107,417/110,215` = `97.46132559089054%` |
| V-A vs 0b differences | all `0` |
| V-B open largest fraction | `0.9727247551232091` (`2,110,981/2,170,173`) |
| V-B open+rehabilitation largest fraction | `0.9736048692892225` (`2,112,891/2,170,173`) |
| V-C hubs | `464/470` |
| V-D hubs | `373/470` = `79.361702%` |
| V-D largest node fraction | `0.8623183497352516` |
| V-D hub pairs | `69,378/110,215` = `62.947874608719324%` |
| V-D plus tertiary hub pairs | same `69,378/110,215` |
| V-D outside hubs | `97`, all airports; full identities were in the cleared `hubs_outside_vd.csv` |
| Multimodal usage counts | `passenger=6816`, `freight/passenger=1228`, `freight=614` |
| Freight-usable links / hubs | `1,842` links; `467/470` hubs |
| East Africa | contiguous `TRUE`; airports `19`, seaports `8`, IWW ports `17`, hubs `44`; own largest `17/44` = `38.636364%`; pairs `191/946` = `20.190275%`; open rail `5243.792 km` |
| Southern Africa | contiguous `TRUE`; hubs `49`; own largest `10/49` = `20.408163%` |
| West Africa | contiguous `TRUE`; hubs `40`; own largest `13/40` = `32.5%` |
| Enumeration | `enumerated=1,000,000`, `capped=TRUE`, `passing=57,716`; top three never computed |
| Seaport field coverage | seaports `178`; `time_*_h` mean `69.213483%`; `capacity_*_tons` mean `68.876404%` |
| Airline reciprocity | `1,010/1,034` = `97.678917%` |
| Open-rail gauge counts | `1067=25494`, `1435=10228`, `1000=6552`, `950=193`, `dual=31` |
| Nodes with differing incident gauges | `railn_555076508`, `railn_556042215` |
| Road pooled length shares | motorway `0.399036%`, trunk `26.556280%`, primary `20.204840%`, secondary `42.932743%`, tertiary `4.242826%`, other `5.664275%` |
| 0c-5 ratios | `1.398618`, `1.926813`, `2.375057`, `1.676180`, `1.816833` — one exceeds `2.0`, so Q12 is NO |

## 6. Known pitfalls already fixed

- `graph_variants.py` previously hit `KeyError: 'distance_km'` and `KeyError: 'length_m'`; the correct columns are now read.
- The COO graph construction was fixed to mirror Phase 0b's symmetric construction.
- Q11's literal criterion is reciprocal A→B and B→A presence on `>= 90%` of route edges. The stored rows are directed, but reciprocal coverage is `97.678917%`.
- Q12 is NO because one retained ratio is `2.375057`.
- Q7 and Q10 question wording in `build_answers.py` was corrected to match the user's exact wording without backticks around `country_adjacency.csv`, `time_*_h`, or `capacity_*_tons`.

## 7. Completion checklist

- [ ] Raw data MD5s still match the Phase 0 baseline.
- [ ] `prepared_graph.npz` regenerated.
- [ ] All variant artifacts regenerated; `hubs_outside_vd.csv` contains all 97 outside hubs with id/name/country/type.
- [ ] `regions.py` finished; `regions_summary.json` and `top_connected_groups.csv` exist.
- [ ] Q9 top three computed from actual metrics; cap status reported.
- [ ] `build_answers.py` executed successfully.
- [ ] `REPORTS/Claude/phase0c_answers.md` contains exactly the 13 questions above, each with YES/NO/UNKNOWN, criterion, numbers and task number.
- [ ] No Phase 0c script is left running when you finish.
