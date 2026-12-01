# Phase 0 — Answers for Claude

| # | Question | Answer | Evidence / task |
| ---: | --- | --- | --- |
| 1 | Are all 10 expected AfTS-Db v3 files present? | YES | T1; `file_inventory.csv`, `environment.txt` |
| 2 | Do all file MD5 checksums match the expected values? | YES | T1; `file_inventory.csv` |
| 3 | Is the CC BY 4.0 licence confirmed from the dataset record? | YES | Zenodo record metadata supplied in project decision; not present in `METADATA.xlsx` (T1/T2) |
| 4 | Is the region confirmed as Africa / AfTS-Db? | YES | T3; all layer bounds and country/ISO code distributions are Africa-oriented |
| 5 | Is a ready-made multimodal GeoPackage present? | YES | T3/T4; `africa_multimodal.gpkg`, 8,658 edges |
| 6 | Does that multimodal file also contain a nodes layer? | NO | T3; only `edges` layer found |
| 7 | Are intermodal transfer links present? | YES | T4; 8,658 cross-infra edges, 8,435 unique endpoint IDs |
| 8 | Are edge-level capacity attributes available? | NO | T5; no capacity/throughput field in any inspected edge layer |
| 9 | Are node-level capacity or activity proxies available? | YES | T2/T5; maritime `capacity_*_tons`, `vessel_count_*`; airport `TotalSeats` |
| 10 | Are observed freight costs or tariffs available? | NO | T6; cost CSVs are capital/O&M/investment; no fare/tariff/rate/price fields |
| 11 | Are any edge speed attributes available? | YES | T5; rail `speed_freight`/`speed_passenger`, road `tag_maxspeed` (partial coverage) |
| 12 | Are edge lengths/distances available with stated units? | YES | T2/T5; `length_m`, `distance_km`; airport route edges have no length field |
| 13 | Are gravity-model weight proxies available? | YES | T2/T8; airport `TotalSeats`, maritime vessel counts/shares/capacities |
| 14 | Is observed shipment demand or historical cascade ground truth present? | NO | T10; no shipment, date, delay, disruption or cascade-outcome fields found |

**INFERRED:** The data can support a hub graph with assumed capacity, speed and cost parameters, but it cannot support real freight prices, real historical cascade validation, delay prediction or a live-synchronised digital-twin claim.
