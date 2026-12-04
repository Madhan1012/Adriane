# Phase 0 — User Report

## What this is

Phase 0 was a **read-only inspection** of the AfTS-Db v3 files in:

`/home/madhan/Projects/Ariadne/data/raw/afts-db`

Nothing was cleaned, changed, deleted, reprojected or overwritten. No simulator, routing, modelling or parameter-tuning code was written. The work only looked at the files and produced evidence.

The final layout is:

- `REPORTS/Claude/` — one file with only the answers Claude asked for.
- `REPORTS/User/` — this single explanation file.
- `REPORTS/Artifacts/AfTS-Db_v3_Phase0/scripts/` — the inspection scripts.
- `REPORTS/Artifacts/AfTS-Db_v3_Phase0/results/` — all artifacts produced by those scripts.

The conda environment is named **`ard`**.

## How to rerun everything

From the repo root:

```bash
conda run -n ard python REPORTS/Artifacts/AfTS-Db_v3_Phase0/scripts/run_all.py
```

All scripts use fixed seed `20261201`, and all outputs go to:

`REPORTS/Artifacts/AfTS-Db_v3_Phase0/results/`

---

## What each script does

| Script | What it does |
| --- | --- |
| `common.py` | Shared settings: data path, output path, expected MD5s, seed, helper functions. |
| `run_all.py` | Runs all other scripts in the correct order. |
| `probe_layers.py` | First quick look at GeoPackage layers, columns and coordinate systems. |
| `inventory.py` | Checks the 10 files, computes MD5s, records OS/Python/package versions. |
| `metadata_dump.py` | Dumps every non-empty cell of `METADATA.xlsx` into Markdown and CSV. |
| `cost_csvs.py` | Inspects the two cost CSV files and their columns. |
| `inventory_columns.py` | Builds a full column list for all layers and files. |
| `nodes_coverage.py` | Counts node points by country and transport mode. |
| `multimodal_deepdive.py` | Inspects all intermodal transfer links. |
| `edge_attributes.py` | Checks route-segment attributes: length, speed, capacity, cost. |
| `airline_routes.py` | Inspects airports, flight routes and OurAirports overlap. |
| `roads_sample.py` | Reads only the road schema plus first 5,000 rows of each road layer. |
| `quality_flags.py` | Collects all data-quality red flags into one list. |

---

## What each output file means

### Main human-readable files

| File | Meaning |
| --- | --- |
| `phase0_report.md` | Full Phase 0 report with all task sections and the 14 answers. |
| `metadata_dump.md` | Every non-empty cell of the metadata spreadsheet in text form. |

### File correctness and environment

| File | Meaning |
| --- | --- |
| `environment.txt` | Computer, Python, packages and checksum results. |
| `file_inventory.csv` | List of files, sizes and MD5s in spreadsheet form. |
| `file_inventory.json` | Same as above, for programs. |

### Metadata

| File | Meaning |
| --- | --- |
| `metadata_cells.csv` | Metadata spreadsheet dumped into CSV. |

### Schema/layer inventories

| File | Meaning |
| --- | --- |
| `column_inventory.csv` | Every column found in every file/layer. |
| `layer_inventory.json` | Layers, row counts, geometry types and coordinate systems. |
| `probe_layers.json` | Early layer probe output. |

### Cost files

| File | Meaning |
| --- | --- |
| `cost_csv_summary.json` | Summary of the two cost CSV files. |
| `cost_csv_columns.csv` | Column-by-column cost summary. |
| `cost_csv_head.csv` | First rows of each cost file. |

### Nodes and country coverage

| File | Meaning |
| --- | --- |
| `nodes_per_country_mode.csv` | Node counts per country per transport mode. |
| `node_coverage_summary.json` | Duplicate IDs, missing geometry, country counts and other node checks. |

### Multimodal links

| File | Meaning |
| --- | --- |
| `multimodal_summary.json` | Main multimodal statistics. |
| `multimodal_edges_no_geometry.csv` | All transfer links without map shapes. |
| `multimodal_link_type_counts.csv` | Counts of rail-road, air-road, sea-road, etc. |
| `multimodal_usage_type_counts.csv` | Passenger / freight / both counts. |
| `multimodal_infra_pairs.csv` | Which transport modes connect to which. |
| `multimodal_transfer_nodes.csv` | Places where transfers happen. |

### Edge attributes

| File | Meaning |
| --- | --- |
| `edge_attribute_summary.json` | Detailed summary of route-segment fields. |
| `edge_attribute_columns.csv` | Same summary in spreadsheet form. |
| `edge_length_unit_checks.json` | Sanity checks for length units. |

### Airports and routes

| File | Meaning |
| --- | --- |
| `airline_routes_summary.json` | Airport and flight-route summary. |
| `airline_top_routes.csv` | Largest routes by seats. |
| `airline_top_airports.csv` | Largest airports by seats/routes. |
| `airline_ourairport_overlap.csv` | Comparison with OurAirports codes. |

### Roads

| File | Meaning |
| --- | --- |
| `roads_sample_summary.json` | Road schema plus first 5,000 rows only. |
| `roads_sample_rows.csv` | Sample road rows. |

### Problems

| File | Meaning |
| --- | --- |
| `quality_flags.json` | Red flags in machine-readable form. |
| `quality_flags.csv` | Same red flags in spreadsheet form. |

---

## What was derived

1. **All 10 expected AfTS-Db v3 files are present** and all MD5 checksums match.

2. **The licence is CC BY 4.0 from the Zenodo record**, but the licence is not written inside `METADATA.xlsx`.

3. **There is a ready-made multimodal file**, `africa_multimodal.gpkg`, with 8,658 transfer links. It has edges only, no nodes layer.

4. **Transfer links exist** between road, rail, air, sea and inland waterway. There are 8,435 unique endpoint IDs involved in cross-mode links. All transfer links are modelled, not observed.

5. **Edge capacities are absent.** No inspected edge layer has capacity or throughput fields. Maritime has `capacity_*_tons`, but those are node/vessel descriptors, not corridor capacity.

6. **Freight costs are absent.** The two cost CSVs contain capital, O&M and investment values, not freight tariffs.

7. **Some speeds exist**, but sparsely: rail has `speed_freight`/`speed_passenger`, and roads have `tag_maxspeed` in a small part of the sample.

8. **Lengths and distances exist with units** in most layers: `length_m` and `distance_km`. Airport route edges have no length field.

9. **Gravity-model weights exist**: airport `TotalSeats`, maritime vessel counts, trade shares and vessel-capacity fields.

10. **There is no observed shipment demand and no historical cascade ground truth.** Demand must be synthetic; delay calibration needs an external dataset; real historical cascade validation is impossible with this data.

11. **Maritime has a coordinate-system mismatch**: nodes are EPSG:3395, edges are EPSG:4326.

12. **The road network is huge**: 2,110,882 nodes and 2,246,823 edges. Phase 0 only read the schema and first 5,000 rows of each layer.

13. **17 data-quality flags** were recorded for Claude to consider before implementation.

---

## Important limits

These data can support a **simulation-based digital twin prototype** with assumed capacities, speeds and costs. They do **not** support claims about real freight prices, real historical cascades, delay prediction or live synchronisation.
