# Ariadne Phase 0b — Answers for Claude

Seed: `20261201`. Raw data was read only. All scripts are in `REPORTS/Artifacts/AfTS-Db_v3_Phase0b/scripts/`; all persisted results are in `REPORTS/Artifacts/AfTS-Db_v3_Phase0b/results/`.

## Required answers

1. Do all multimodal edge endpoints resolve to a node in some layer? (State the dangling count.) — **YES** — Evidence: 8,435/8,435 unique endpoints resolved; dangling unique endpoints = 0, dangling endpoint records = 0; per-layer unique endpoint match rates: airport 234 (2.774%), maritime 175 (2.075%), IWW 132 (1.565%), rail 3,715 (44.043%), road 4,179 (49.544%). (Task 0b-1; `endpoint_resolution_summary.json`)
2. Does the assembled graph have one large connected component holding at least 90% of nodes? (State the exact fraction.) — **YES** — Evidence: largest component = 2,119,490/2,170,173 nodes; exact fraction = 0.9766456406931613; connected components = 362. (Task 0b-1; `assembled_graph_summary.json`)
3. Are at least 90% of hubs (airports, seaports, IWW ports) inside the largest component? (State the number.) — **YES** — Evidence: 464/470 hubs in largest component (98.723404%); airports=234, seaports=178, IWW ports=58. (Task 0b-1; `assembled_graph_summary.json`)
4. What fraction of hub pairs are mutually reachable? — **YES** — Evidence: fraction = 0.9746132559089054 (97.461326%); 107,417/110,215 hub pairs. (Task 0b-1; `assembled_graph_summary.json`)
5. Do road edges have a road-class column, and is `tag_maxspeed` populated for more than 50% of edges across all 5 offsets? — **NO** — Evidence: road-class columns present are `tag_highway` and `asset_type`; pooled `tag_maxspeed` non-null = 2,139/25,000 (8.556%), null = 91.444%. (Task 0b-3; `roads_offsets_summary.json`)
6. Do rail edges have speed values for more than 50% of edges? — **NO** — Evidence: `speed_freight` non-null = 1,156/51,452 (2.247%); `speed_passenger` non-null = 421/51,452 (0.818%). (Task 0b-4; `rail_iww_attributes_summary.json`)
7. Do IWW edges have any speed, depth, or capacity field? — **UNKNOWN** — Evidence: no column matching speed/depth/draught/draft/capacity/throughput/tonnage found in the IWW edge schema; matching columns = []. (Task 0b-4; `rail_iww_attributes_summary.json`)
8. Is there a documented unit for every column in the two cost CSVs? — **NO** — Evidence: only `length_km` maps to `METADATA.xlsx` sheet `edges` row 11 (`length(/distance)_m (/km)`); all USD cost/investment columns have `UNKNOWN` documented unit in `cost_csv_columns_units.csv`. (Task 0b-5)
9. Do cost CSV rows join to GeoPackage edges? (State the join key and success rate.) — **YES** — Evidence: `africa_corridors_costs.csv.corridor_name` → `africa_roads_network.gpkg::edges.corridor_name`, trimmed exact 39/41 = 95.122% (slash-token 100.000%); `africa_rails_costs.csv.line` → `africa_railways_network.gpkg::edges.line`, trimmed exact 1009/1010 = 99.901%. Costs are given per cost-CSV row, not per km. (Task 0b-5)
10. Do airline-route edges resolve to airports with coordinates at more than 95%? — **YES** — Evidence: 1,034/1,034 route edges have both endpoints resolved to airport nodes with non-null geometry (100.000%). (Task 0b-6; `airline_routes_summary.json`)
11. Does at least one group of 3 to 8 contiguous countries contain all five modes in one connected component? (List the top three.) — **YES** — Evidence: top three = AGO; COD; DZA; EGY; LBY; MAR; NGA; TZA (186 hubs); AGO; COD; DZA; EGY; LBY; MAR; NGA; TUN (184 hubs); AGO; COD; DZA; EGY; MAR; NGA; TUN; TZA (183 hubs); contiguity derived from cross-border edges in the assembled data; all five modes present. (Task 0b-2; `candidate_subregions.csv`)
12. Can single-source Dijkstra on the full road graph run on this machine? (State seconds per source and peak RAM.) — **YES** — Evidence: build=4.4487s; per source=0.3565s; 0.3801s; 0.3403s; 0.3141s; 0.3295s; mean=0.3441s; peak RAM=1.082 GiB (1,134,584 KB); machine RAM total=16,123,039,744 bytes, available at start=6,461,886,464 bytes. (Task 0b-8; benchmark printed, not persisted)
13. Are all 17 quality flags reproduced verbatim in the file? — **YES** — Evidence: 17 rows copied byte-for-byte to `quality_flags_phase0_verbatim.csv` and reproduced in section 0b-7 below. (Task 0b-7)
14. Is anything in Phase 0b blocked or unfinished? (If yes, list exactly what and why.) — **NO** — Evidence: all tasks 0b-1 to 0b-8 completed; no blocked or unfinished item recorded.

## 0b-1 — Node resolution and one assembled graph

### Endpoint resolution by layer

| Layer | Node layer | Node-layer IDs | Multimodal unique endpoints matched | Match rate over 8,435 endpoints | Endpoint records matched | Endpoint-record match rate | Match rate over layer nodes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| airport | `africa_airport_network.gpkg::nodes` | 234 | 234 | 2.774155% | 480 | 2.772003% | 100.000000% |
| maritime | `africa_maritime_network.gpkg::nodes` | 320 | 175 | 2.074689% | 460 | 2.656503% | 54.687500% |
| inland_waterway | `africa_iww_network.gpkg::nodes` | 1,445 | 132 | 1.564908% | 288 | 1.663202% | 9.134948% |
| rail | `africa_railways_network.gpkg::nodes` | 51,348 | 3,715 | 44.042679% | 7,576 | 43.751444% | 7.234946% |
| road | `africa_roads_network.gpkg::nodes` | 2,110,882 | 4,179 | 49.543568% | 8,512 | 49.156849% | 0.197974% |

Dangling endpoints: unique = 0; endpoint records = 0. Multimodal endpoints found in more than one layer = 0.

### Assembled graph

Undirected graph built from endpoints of all mode edge layers plus multimodal edges: nodes = 2,170,173; edge records = 2,310,184; unique undirected edges after duplicate collapse = 2,304,101; connected components = 362; largest component = 2,119,490 nodes; fraction = 0.9766456406931613.

| Rank | Component label | Node count |
| ---: | ---: | ---: |
| 1 | 0 | 2,119,490 |
| 2 | 346 | 11,338 |
| 3 | 37 | 6,493 |
| 4 | 355 | 4,593 |
| 5 | 40 | 3,937 |
| 6 | 347 | 3,547 |
| 7 | 38 | 3,055 |
| 8 | 349 | 890 |
| 9 | 348 | 885 |
| 10 | 359 | 681 |

| Mode | Node count | Nodes in largest component | Fraction in largest component |
| --- | ---: | ---: | ---: |
| airport | 234 | 228 | 0.974359 |
| maritime | 320 | 320 | 1.000000 |
| inland_waterway | 1,445 | 1,445 | 1.000000 |
| rail | 51,348 | 50,626 | 0.985939 |
| road | 2,110,882 | 2,066,867 | 0.979149 |

Hub set (all airports + maritime nodes with infra='port' + IWW nodes with infra='IWW port'): airports=234, seaports=178, IWW ports=58, total=470; hubs in largest component=464; hub pairs mutually reachable=107,417/110,215 (97.461326%).

## 0b-2 — Country coverage and candidate sub-region groups

`country_mode_coverage.csv` has 61 rows. Top 10 contiguous groups of 3–8 countries containing all five modes, scored by sum of hubs in the largest component:

| Rank | Countries | Count | Hubs in largest component | Hub total | Modes |
| ---: | --- | ---: | ---: | ---: | --- |
| 1 | AGO; COD; DZA; EGY; LBY; MAR; NGA; TZA | 8 | 186 | 186 | road; rail; air; sea; inland_waterway |
| 2 | AGO; COD; DZA; EGY; LBY; MAR; NGA; TUN | 8 | 184 | 184 | road; rail; air; sea; inland_waterway |
| 3 | AGO; COD; DZA; EGY; MAR; NGA; TUN; TZA | 8 | 183 | 183 | road; rail; air; sea; inland_waterway |
| 4 | AGO; COD; DZA; EGY; LBY; MAR; NGA; ZAF | 8 | 183 | 184 | road; rail; air; sea; inland_waterway |
| 5 | AGO; COD; DZA; EGY; MAR; NGA; TZA; ZAF | 8 | 182 | 183 | road; rail; air; sea; inland_waterway |
| 6 | AGO; COD; DZA; EGY; LBY; MAR; TUN; TZA | 8 | 182 | 182 | road; rail; air; sea; inland_waterway |
| 7 | AGO; COD; DZA; EGY; LBY; MAR; NGA; SDN | 8 | 182 | 182 | road; rail; air; sea; inland_waterway |
| 8 | AGO; COD; DZA; EGY; LBY; MAR; MOZ; NGA | 8 | 182 | 185 | road; rail; air; sea; inland_waterway |
| 9 | AGO; COD; DZA; EGY; MAR; NGA; SDN; TZA | 8 | 181 | 181 | road; rail; air; sea; inland_waterway |
| 10 | AGO; COD; DZA; EGY; MAR; MOZ; NGA; TZA | 8 | 181 | 184 | road; rail; air; sea; inland_waterway |

## 0b-3 — Roads: schema re-check with five offsets

Road edge layer full feature count from `read_info`: 2,246,823. Offsets used: 0, 449364, 898729, 1348093, 1797458; rows per offset = 5,000; pooled rows = 25,000. No full load was performed.

All columns: `id`, `from_id`, `to_id`, `from_iso3`, `to_iso3`, `component`, `border_road`, `corridor_name`, `length_m`, `osm_way_id`, `tag_highway`, `tag_surface`, `tag_bridge`, `tag_maxspeed`, `tag_lanes`, `bridge`, `paved`, `material`, `lanes`, `asset_type`, `source`.

| Offset | tag_maxspeed null % | tag_lanes null % | lanes null % | tag_surface null % | material null % | length_m null % |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 94.620 | 79.540 | 0.000 | 36.120 | 0.000 | 0.000 |
| 449,364 | 92.820 | 72.440 | 0.000 | 35.340 | 0.000 | 0.000 |
| 898,729 | 98.700 | 79.920 | 0.000 | 14.820 | 0.000 | 0.000 |
| 1,348,093 | 79.920 | 80.320 | 0.000 | 15.040 | 0.000 | 0.000 |
| 1,797,458 | 91.160 | 94.240 | 0.000 | 37.680 | 0.000 | 0.000 |

Pooled road class/type counts:

| Column | Value | Count |
| --- | --- | ---: |
| `tag_highway` | secondary | 8,737 |
| `tag_highway` | trunk | 7,453 |
| `tag_highway` | primary | 5,059 |
| `tag_highway` | tertiary | 1,112 |
| `tag_highway` | residential | 890 |
| `tag_highway` | track | 629 |
| `tag_highway` | unclassified | 627 |
| `tag_highway` | service | 463 |
| `tag_highway` | motorway | 29 |
| `tag_highway` | construction | 1 |
| `asset_type` | road_secondary | 8,375 |
| `asset_type` | road_trunk | 7,243 |
| `asset_type` | road_primary | 4,880 |
| `asset_type` | road_tertiary | 1,096 |
| `asset_type` | road_unpaved | 986 |
| `asset_type` | road_residential | 890 |
| `asset_type` | road_bridge | 783 |
| `asset_type` | road_unclassified | 619 |
| `asset_type` | road_paved | 105 |
| `asset_type` | road_motorway | 23 |

First-5,000 comparison: first offset matches Phase 0 first 5,000 rows = True; new pooled `tag_highway` values = ['construction', 'motorway']; `tag_maxspeed` null % first offset = 94.620, pooled = 91.444; result changed = True.

## 0b-4 — Rail and IWW edge attributes

### Rail

Rows: 51,452. Non-geometry columns: `id`, `from_id`, `to_id`, `infra`, `gauge`, `line`, `status`, `mode`, `structure`, `speed_freight`, `speed_passenger`, `electrified`, `length_m`, `component`, `country`, `from_iso3`, `to_iso3`, `comment`, `source`.

| Target group | Column | Null % |
| --- | --- | ---: |
| speed | `speed_freight` | 97.753246 |
| speed | `speed_passenger` | 99.181762 |
| gauge | `gauge` | 0.001944 |
| status_operational | `status` | 0.000000 |
| status_operational | `electrified` | 1.947446 |
| track_count | UNKNOWN | UNKNOWN |

Status distinct values:

| Column | Value | Count |
| --- | --- | ---: |
| `status` | open | 42,498 |
| `status` | disused | 4,646 |
| `status` | rehabilitation | 1,964 |
| `status` | proposed | 515 |
| `status` | abandoned | 508 |
| `status` | unknown | 471 |
| `status` | construction | 435 |
| `status` | razed | 172 |
| `status` | planned | 125 |
| `status` | suspended | 118 |

`electrified` distinct values:

| Column | Value | Count |
| --- | --- | ---: |
| `electrified` | tbc | 45,419 |
| `electrified` | y | 4,639 |
| `electrified` | UNKNOWN | 1,002 |
| `electrified` | n | 392 |

### Inland waterway

Rows: 1,463. Non-geometry columns: `id`, `from_id`, `to_id`, `from_infra`, `to_infra`, `from_iso_a3`, `to_iso_a3`, `component`, `length_m`, `from_waterbody`, `to_waterbody`, `source`.

Speed/depth/draught/capacity-like fields: []. Result: UNKNOWN: no matching column in schema.

## 0b-5 — Cost CSVs

Every column, documented unit and METADATA citation:

| File | Column | Documented unit | METADATA sheet | METADATA row | METADATA cell | Cell value |
| --- | --- | --- | --- | --- | --- | --- |
| africa_corridors_costs.csv | `Unnamed: 0` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_corridors_costs.csv | `corridor_name` | UNKNOWN | edges | 33 | B33 | corridor_name |
| africa_corridors_costs.csv | `length_km` | number; length in meters (/km), per METADATA row text | edges | 11 | A11 | length(/distance)_m (/km) |
| africa_corridors_costs.csv | `min_capital_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_corridors_costs.csv | `max_capital_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_corridors_costs.csv | `median_capital_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_corridors_costs.csv | `min_OM_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_corridors_costs.csv | `max_OM_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_corridors_costs.csv | `median_OM_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_corridors_costs.csv | `investment_min_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_corridors_costs.csv | `investment_max_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_corridors_costs.csv | `investment_median_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_rails_costs.csv | `Unnamed: 0` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_rails_costs.csv | `line` | UNKNOWN | edges | 20 | B20 | line |
| africa_rails_costs.csv | `status` | UNKNOWN | edges | 21 | B21 | status |
| africa_rails_costs.csv | `length_km` | number; length in meters (/km), per METADATA row text | edges | 11 | A11 | length(/distance)_m (/km) |
| africa_rails_costs.csv | `min_capital_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_rails_costs.csv | `max_capital_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_rails_costs.csv | `median_capital_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_rails_costs.csv | `min_OM_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_rails_costs.csv | `max_OM_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_rails_costs.csv | `median_OM_cost_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_rails_costs.csv | `investment_min_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_rails_costs.csv | `investment_max_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |
| africa_rails_costs.csv | `investment_median_USD_2025` | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN |

`africa_corridors_costs.csv`: rows = 41; row representation = one row per corridor_name; non-null key rows = 41; distinct keys = 41. Join: `corridor_name` → `africa_roads_network.gpkg::edges.corridor_name`; raw exact = 38/41 (92.683%); trimmed exact = 39/41 (95.122%); slash-token = 41/41 (100.000%). Cost basis: per cost-CSV row (corridor or railway line), not per km and not per GeoPackage edge.

`africa_rails_costs.csv`: rows = 1,010; row representation = one row per railway line; non-null key rows = 1,009; distinct keys = 987. Join: `line` → `africa_railways_network.gpkg::edges.line`; raw exact = 1009/1010 (99.901%); trimmed exact = 1009/1010 (99.901%); slash-token = 987/1010 (97.723%). Cost basis: per cost-CSV row (corridor or railway line), not per km and not per GeoPackage edge.

## 0b-6 — Airline routes

Route edges: 1,034; both endpoints resolved to airport nodes with non-null geometry = 1,034 (100.000%). Unique route endpoint IDs = 135; with coordinates = 135 (100.000%).

| Requested attribute group | Column | Null % |
| --- | --- | ---: |
| seats | `TotalSeats` | 0.000 |
| frequency | UNKNOWN | UNKNOWN |
| airline | UNKNOWN | UNKNOWN |
| distance | UNKNOWN | UNKNOWN |

All airline-route columns:

| Column | Null % | Non-null | Distinct |
| --- | ---: | ---: | ---: |
| `id` | 0.000 | 1,034 | 1,034 |
| `from_id` | 0.000 | 1,034 | 130 |
| `to_id` | 0.000 | 1,034 | 134 |
| `name_1` | 0.000 | 1,034 | 130 |
| `name_2` | 0.000 | 1,034 | 134 |
| `Orig` | 0.000 | 1,034 | 130 |
| `Dest` | 0.000 | 1,034 | 134 |
| `from_iso3` | 0.000 | 1,034 | 57 |
| `to_iso3` | 0.000 | 1,034 | 57 |
| `TotalSeats` | 0.000 | 1,034 | 757 |
| `source` | 0.000 | 1,034 | 1 |

## 0b-7 — Quality flags reproduced verbatim

Source: Phase 0 `quality_flags.csv`; byte-for-byte copy: `quality_flags_phase0_verbatim.csv`; flag count = 17.

| Flag ID | Layer | Count (verbatim evidence field) | One-line description (verbatim flag field) |
| --- | --- | --- | --- |
| DQ01 | africa_maritime_network.gpkg::nodes; africa_maritime_network.gpkg::edges | nodes=EPSG:3395; edges=EPSG:4326 | Maritime nodes and edges use different CRS |
| DQ02 | africa_multimodal.gpkg | layers=['africa_multimodal.gpkg::edges'] | Multimodal GeoPackage has edges but no nodes layer |
| DQ03 | africa_iww_network.gpkg::edges; africa_maritime_network.gpkg::edges; africa_multimodal.gpkg::edges; africa_railways_network.gpkg::edges; africa_roads_network.gpkg::edges | africa_iww_network.gpkg::edges: []; africa_maritime_network.gpkg::edges: []; africa_multimodal.gpkg::edges: []; africa_railways_network.gpkg::edges: []; africa_roads_network.gpkg::edges: [] | No edge-level capacity fields found in inspected edge layers |
| DQ04 | africa_airport_network.gpkg::edges; africa_iww_network.gpkg::edges; africa_maritime_network.gpkg::edges; africa_multimodal.gpkg::edges; africa_railways_network.gpkg::edges; africa_roads_network.gpkg::edges | africa_airport_network.gpkg::edges: []; africa_iww_network.gpkg::edges: []; africa_maritime_network.gpkg::edges: []; africa_multimodal.gpkg::edges: []; africa_railways_network.gpkg::edges: []; africa_roads_network.gpkg::edges: [] | No edge-level cost, fare, tariff, rate or price fields found |
| DQ05 | africa_corridors_costs.csv; africa_rails_costs.csv | headers include: min_capital_cost_USD_2025 max_capital_cost_USD_2025 median_capital_cost_USD_2025 min_OM_cost_USD_2025 max_OM_cost_USD_2025 median_OM_cost_USD_2025 investment_min_USD_2025 investment_max_USD_2025 investment_median_USD_2025 | Cost CSVs are capital/O&M/investment tables, not freight tariffs |
| DQ06 | africa_railways_network.gpkg::edges; africa_roads_network.gpkg::edges | rail speed_freight non_null=1156/51452; road tag_maxspeed non_null=269/5000 (first 5000 road edges only) | Speed attributes are sparse |
| DQ07 | africa_multimodal.gpkg::edges | min=5.531e-09 m; p25=47.714 m; max=2991.304 m | Multimodal length_m contains effectively zero values |
| DQ08 | africa_multimodal.gpkg::edges | directional matches=4329/8658; canonical-order matches=8658/8658; inferred order=['air', 'IWW', 'sea', 'rail', 'road'] | Multimodal link_type is a canonical unordered pair, not a directional from-to label |
| DQ09 | africa_multimodal.gpkg::edges | source values=[{'value': "['Modelled']", 'count': 8658}] | All multimodal transfer links are modelled |
| DQ10 | africa_multimodal.gpkg::edges | passenger=6816, freight/passenger=1228, freight=614 of 8658 | Multimodal links are predominantly passenger-oriented |
| DQ11 | africa_airport_network.gpkg::nodes | non_null=233; null_or_non_numeric=1 | One airport node lacks TotalSeats |
| DQ12 | africa_airport_network.gpkg::nodes; africa_airport_ourairport.gpkg::nodes | IATA overlap=210/234; network codes absent from OurAirports=24 | OurAirports file does not contain every airport-network IATA code |
| DQ13 | africa_rails_costs.csv | median_capital_cost_USD_2025 zeros=967/1977 | Most rail cost-CSV rows have zero estimated cost |
| DQ14 | africa_iww_network.gpkg::nodes | name_non_null=173/1445; infra values include 'IWW route' | Most IWW nodes have no name |
| DQ15 | africa_maritime_network.gpkg::nodes | fields=['capacity_container_tons', 'capacity_drybulk_tons', 'capacity_generalcargo_tons', 'capacity_roro_tons', 'capacity_tanker_tons'] | Maritime capacity fields are node/vessel descriptors, not corridor capacity |
| DQ16 | inspected AfTS-Db schemas | No column in the inspected layers contains shipment, date, delay, disruption or cascade outcome fields. | No observed shipment demand, delay records or historical cascade outcomes found in AfTS-Db schemas |
| DQ17 | africa_roads_network.gpkg::nodes; africa_roads_network.gpkg::edges | nodes=2110882; edges=2246823; Phase 0 read schema and first 5000 features of each layer only | Road network is too large for full loading in Phase 0 |

Verbatim CSV rows:

```csv
flag_id,severity,flag,evidence,implication,task,source_outputs
DQ01,high,Maritime nodes and edges use different CRS,nodes=EPSG:3395; edges=EPSG:4326,"Any join, distance calculation or map overlay must handle the mismatch explicitly.",T3/T5,layer_inventory.json; edge_attribute_summary.json
DQ02,medium,Multimodal GeoPackage has edges but no nodes layer,layers=['africa_multimodal.gpkg::edges'],Node attributes must be sourced from the mode-specific node layers; multimodal endpoints are inferred from edge IDs.,T4/T7,layer_inventory.json; multimodal_summary.json
DQ03,high,No edge-level capacity fields found in inspected edge layers,africa_iww_network.gpkg::edges: []; africa_maritime_network.gpkg::edges: []; africa_multimodal.gpkg::edges: []; africa_railways_network.gpkg::edges: []; africa_roads_network.gpkg::edges: [],Edge capacities for the simulator must be assumed or inferred; do not treat node vessel/seat fields as edge capacity.,T5/T6,edge_attribute_summary.json; metadata_dump.md
DQ04,high,"No edge-level cost, fare, tariff, rate or price fields found",africa_airport_network.gpkg::edges: []; africa_iww_network.gpkg::edges: []; africa_maritime_network.gpkg::edges: []; africa_multimodal.gpkg::edges: []; africa_railways_network.gpkg::edges: []; africa_roads_network.gpkg::edges: [],Freight cost parameters cannot be read directly from the geopackages.,T5/T6,edge_attribute_summary.json
DQ05,high,"Cost CSVs are capital/O&M/investment tables, not freight tariffs",headers include: min_capital_cost_USD_2025 max_capital_cost_USD_2025 median_capital_cost_USD_2025 min_OM_cost_USD_2025 max_OM_cost_USD_2025 median_OM_cost_USD_2025 investment_min_USD_2025 investment_max_USD_2025 investment_median_USD_2025,Use them only as infrastructure-investment context; freight rates must come from cited assumptions or external sources.,T6,cost_csv_summary.json; metadata_dump.md
DQ06,medium,Speed attributes are sparse,rail speed_freight non_null=1156/51452; road tag_maxspeed non_null=269/5000 (first 5000 road edges only),Free-flow speeds for most edges must be assumed or derived from road class / mode defaults.,T5/T9,edge_attribute_summary.json; roads_sample_summary.json
DQ07,medium,Multimodal length_m contains effectively zero values,min=5.531e-09 m; p25=47.714 m; max=2991.304 m,Filter or explicitly justify near-zero transfer lengths before using them in generalised cost.,T4/T5,multimodal_summary.json
DQ08,medium,"Multimodal link_type is a canonical unordered pair, not a directional from-to label","directional matches=4329/8658; canonical-order matches=8658/8658; inferred order=['air', 'IWW', 'sea', 'rail', 'road']",Do not infer direction from link_type; use from_infra/to_infra for direction.,T4,multimodal_summary.json
DQ09,medium,All multimodal transfer links are modelled,"source values=[{'value': ""['Modelled']"", 'count': 8658}]","Treat transfer links as synthetic connectivity, not observed transfers.",T4,multimodal_summary.json
DQ10,medium,Multimodal links are predominantly passenger-oriented,"passenger=6816, freight/passenger=1228, freight=614 of 8658",Freight-specific transfer links are a small subset; assumptions are needed for freight transfers.,T4,multimodal_summary.json
DQ11,low,One airport node lacks TotalSeats,non_null=233; null_or_non_numeric=1,Handle missing gravity weight explicitly; do not silently coerce to zero without declaring it.,T8,airline_routes_summary.json
DQ12,low,OurAirports file does not contain every airport-network IATA code,IATA overlap=210/234; network codes absent from OurAirports=24,Use the airport network as authoritative for routes; OurAirports is an auxiliary attribute source only.,T8,airline_routes_summary.json
DQ13,medium,Most rail cost-CSV rows have zero estimated cost,median_capital_cost_USD_2025 zeros=967/1977,Zero may mean unknown/not estimated rather than free; do not use as a freight rate.,T6,cost_csv_summary.json
DQ14,low,Most IWW nodes have no name,name_non_null=173/1445; infra values include 'IWW route',"Do not rely on names for hub selection; use IDs, geometry and country/waterbody attributes.",T7,node_coverage_summary.json
DQ15,high,"Maritime capacity fields are node/vessel descriptors, not corridor capacity","fields=['capacity_container_tons', 'capacity_drybulk_tons', 'capacity_generalcargo_tons', 'capacity_roro_tons', 'capacity_tanker_tons']",They may inform hub throughput assumptions (INFERRED) but cannot be used as observed edge capacity.,T3/T5/T6,layer_inventory.json; metadata_dump.md
DQ16,high,"No observed shipment demand, delay records or historical cascade outcomes found in AfTS-Db schemas","No column in the inspected layers contains shipment, date, delay, disruption or cascade outcome fields.",Demand is synthetic; ML-1 needs an external delay dataset; cascades cannot be backtested against real outcomes.,T3/T5/T6/T7/T8,column_inventory.csv; metadata_dump.md
DQ17,medium,Road network is too large for full loading in Phase 0,nodes=2110882; edges=2246823; Phase 0 read schema and first 5000 features of each layer only,Road-derived facts in this report are explicitly sample-based; full-graph decisions belong to Phase 1.,T3/T9,layer_inventory.json; roads_sample_summary.json
```

## 0b-8 — Compute feasibility benchmark

Benchmark only; no result file was persisted. Method: scipy.sparse COO/CSR undirected road graph with `length_m`, then `scipy.sparse.csgraph.dijkstra` from 5 road nodes chosen with seed `20261201`.

Status = success; road edge records read = 2,246,823; valid length edges = 2,246,823; graph nodes = 2,116,822; directed nonzero entries = 4,491,969; build seconds = 4.448699; mean seconds per source = 0.344087; peak RSS = 1,134,584 KB (1.082 GiB).

| Source node ID | Seconds | Reachable nodes |
| --- | ---: | ---: |
| `africa-latest_29_153233` | 0.356463 | 2,008,975 |
| `africa-latest_21_1852543` | 0.380101 | 2,008,975 |
| `africa-latest_13_551949` | 0.340262 | 2,008,975 |
| `africa-latest_34_154204` | 0.314141 | 2,008,975 |
| `africa-latest_36_135585` | 0.329468 | 2,008,975 |

Machine RAM: total = 16,123,039,744 bytes; available at start = 6,461,886,464 bytes; swap total = 8,061,448,192 bytes.
