"""Task 10: consolidate data-quality red flags from the Phase 0 evidence files."""

from __future__ import annotations

import json

from common import OUT_DIR, utc_now, write_csv, write_json


def load(name: str) -> dict:
    return json.loads((OUT_DIR / name).read_text(encoding="utf-8"))


def main() -> None:
    layer_inv = load("layer_inventory.json")["layers"]
    edge = load("edge_attribute_summary.json")["layers"]
    multi = load("multimodal_summary.json")
    nodes = load("node_coverage_summary.json")["layers"]
    airline = load("airline_routes_summary.json")
    costs = load("cost_csv_summary.json")["files"]

    flags = []

    def add(flag_id, severity, flag, evidence, implication, task, sources):
        flags.append(
            {
                "flag_id": flag_id,
                "severity": severity,
                "flag": flag,
                "evidence": evidence,
                "implication": implication,
                "task": task,
                "source_outputs": "; ".join(sources),
            }
        )

    maritime_node_crs = layer_inv["africa_maritime_network.gpkg::nodes"]["crs"]
    maritime_edge_crs = layer_inv["africa_maritime_network.gpkg::edges"]["crs"]
    if maritime_node_crs != maritime_edge_crs:
        add(
            "DQ01",
            "high",
            "Maritime nodes and edges use different CRS",
            f"nodes={maritime_node_crs}; edges={maritime_edge_crs}",
            "Any join, distance calculation or map overlay must handle the mismatch explicitly.",
            "T3/T5",
            ["layer_inventory.json", "edge_attribute_summary.json"],
        )

    multi_keys = [k for k in layer_inv if k.startswith("africa_multimodal.gpkg::")]
    if not any(k.endswith("::nodes") for k in multi_keys):
        add(
            "DQ02",
            "medium",
            "Multimodal GeoPackage has edges but no nodes layer",
            f"layers={multi_keys}",
            "Node attributes must be sourced from the mode-specific node layers; multimodal endpoints are inferred from edge IDs.",
            "T4/T7",
            ["layer_inventory.json", "multimodal_summary.json"],
        )

    no_capacity = [
        f"{key}: {value['capacity_like_fields']}"
        for key, value in edge.items()
        if not value["capacity_like_fields"]
    ]
    if no_capacity:
        add(
            "DQ03",
            "high",
            "No edge-level capacity fields found in inspected edge layers",
            "; ".join(no_capacity),
            "Edge capacities for the simulator must be assumed or inferred; do not treat node vessel/seat fields as edge capacity.",
            "T5/T6",
            ["edge_attribute_summary.json", "metadata_dump.md"],
        )

    no_cost = [
        f"{key}: {value['cost_like_fields']}"
        for key, value in edge.items()
        if not value["cost_like_fields"]
    ]
    if no_cost:
        add(
            "DQ04",
            "high",
            "No edge-level cost, fare, tariff, rate or price fields found",
            "; ".join(no_cost),
            "Freight cost parameters cannot be read directly from the geopackages.",
            "T5/T6",
            ["edge_attribute_summary.json"],
        )

    cost_headers = " ".join(costs["africa_corridors_costs.csv"]["source_header_evidence"])
    add(
        "DQ05",
        "high",
        "Cost CSVs are capital/O&M/investment tables, not freight tariffs",
        f"headers include: {cost_headers}",
        "Use them only as infrastructure-investment context; freight rates must come from cited assumptions or external sources.",
        "T6",
        ["cost_csv_summary.json", "metadata_dump.md"],
    )

    rail_speed = edge["africa_railways_network.gpkg::edges"]["columns"]["speed_freight"]["numeric"]
    road_speed = edge["africa_roads_network.gpkg::edges"]["columns"]["tag_maxspeed"]["numeric"]
    add(
        "DQ06",
        "medium",
        "Speed attributes are sparse",
        f"rail speed_freight non_null={rail_speed['non_null']}/{rail_speed['non_null'] + rail_speed['null_or_non_numeric']}; "
        f"road tag_maxspeed non_null={road_speed['non_null']}/{road_speed['non_null'] + road_speed['null_or_non_numeric']} (first 5000 road edges only)",
        "Free-flow speeds for most edges must be assumed or derived from road class / mode defaults.",
        "T5/T9",
        ["edge_attribute_summary.json", "roads_sample_summary.json"],
    )

    add(
        "DQ07",
        "medium",
        "Multimodal length_m contains effectively zero values",
        f"min={multi['length_m']['min']:.3e} m; p25={multi['length_m']['p25']:.3f} m; max={multi['length_m']['max']:.3f} m",
        "Filter or explicitly justify near-zero transfer lengths before using them in generalised cost.",
        "T4/T5",
        ["multimodal_summary.json"],
    )

    add(
        "DQ08",
        "medium",
        "Multimodal link_type is a canonical unordered pair, not a directional from-to label",
        f"directional matches={multi['link_type_matches_directional_from_to_infra']}/{multi['rows']}; "
        f"canonical-order matches={multi['link_type_matches_canonical_mode_order']}/{multi['rows']}; "
        f"inferred order={multi['link_type_canonical_mode_order_inferred']}",
        "Do not infer direction from link_type; use from_infra/to_infra for direction.",
        "T4",
        ["multimodal_summary.json"],
    )

    add(
        "DQ09",
        "medium",
        "All multimodal transfer links are modelled",
        f"source values={multi['source']['top_values']}",
        "Treat transfer links as synthetic connectivity, not observed transfers.",
        "T4",
        ["multimodal_summary.json"],
    )

    usage = {item["value"]: item["count"] for item in multi["usage_type"]["top_values"]}
    add(
        "DQ10",
        "medium",
        "Multimodal links are predominantly passenger-oriented",
        f"passenger={usage.get('passenger')}, freight/passenger={usage.get('freight/passenger')}, freight={usage.get('freight')} of {multi['rows']}",
        "Freight-specific transfer links are a small subset; assumptions are needed for freight transfers.",
        "T4",
        ["multimodal_summary.json"],
    )

    node_seats = airline["airport_network"]["nodes"]["TotalSeats"]
    if node_seats["null_or_non_numeric"]:
        add(
            "DQ11",
            "low",
            "One airport node lacks TotalSeats",
            f"non_null={node_seats['non_null']}; null_or_non_numeric={node_seats['null_or_non_numeric']}",
            "Handle missing gravity weight explicitly; do not silently coerce to zero without declaring it.",
            "T8",
            ["airline_routes_summary.json"],
        )

    overlap = airline["overlap"]
    add(
        "DQ12",
            "low",
        "OurAirports file does not contain every airport-network IATA code",
        f"IATA overlap={overlap['iata_overlap_count']}/{overlap['airport_network_iata_codes']}; "
        f"network codes absent from OurAirports={overlap['airport_network_iata_codes'] - overlap['iata_overlap_count']}",
        "Use the airport network as authoritative for routes; OurAirports is an auxiliary attribute source only.",
        "T8",
        ["airline_routes_summary.json"],
    )

    rail_cost = costs["africa_rails_costs.csv"]["column_summaries"]["median_capital_cost_USD_2025"]["numeric"]
    add(
        "DQ13",
        "medium",
        "Most rail cost-CSV rows have zero estimated cost",
        f"median_capital_cost_USD_2025 zeros={rail_cost['zeros']}/{rail_cost['zeros'] + rail_cost['non_null']}",
        "Zero may mean unknown/not estimated rather than free; do not use as a freight rate.",
        "T6",
        ["cost_csv_summary.json"],
    )

    iww = nodes["inland_waterway::africa_iww_network.gpkg::nodes"]
    add(
        "DQ14",
        "low",
        "Most IWW nodes have no name",
        f"name_non_null={iww['name_non_null']}/{iww['rows']}; infra values include 'IWW route'",
        "Do not rely on names for hub selection; use IDs, geometry and country/waterbody attributes.",
        "T7",
        ["node_coverage_summary.json"],
    )

    maritime_capacity = [
        c
        for c in layer_inv["africa_maritime_network.gpkg::nodes"]["fields"]
        if c.startswith("capacity_")
    ]
    add(
        "DQ15",
        "high",
        "Maritime capacity fields are node/vessel descriptors, not corridor capacity",
        f"fields={maritime_capacity}",
        "They may inform hub throughput assumptions (INFERRED) but cannot be used as observed edge capacity.",
        "T3/T5/T6",
        ["layer_inventory.json", "metadata_dump.md"],
    )

    add(
        "DQ16",
        "high",
        "No observed shipment demand, delay records or historical cascade outcomes found in AfTS-Db schemas",
        "No column in the inspected layers contains shipment, date, delay, disruption or cascade outcome fields.",
        "Demand is synthetic; ML-1 needs an external delay dataset; cascades cannot be backtested against real outcomes.",
        "T3/T5/T6/T7/T8",
        ["column_inventory.csv", "metadata_dump.md"],
    )

    add(
        "DQ17",
        "medium",
        "Road network is too large for full loading in Phase 0",
        f"nodes={layer_inv['africa_roads_network.gpkg::nodes']['features']}; "
        f"edges={layer_inv['africa_roads_network.gpkg::edges']['features']}; "
        "Phase 0 read schema and first 5000 features of each layer only",
        "Road-derived facts in this report are explicitly sample-based; full-graph decisions belong to Phase 1.",
        "T3/T9",
        ["layer_inventory.json", "roads_sample_summary.json"],
    )

    write_json(
        "quality_flags.json",
        {"generated_utc": utc_now(), "flags": flags},
    )
    write_csv(
        "quality_flags.csv",
        flags,
        ["flag_id", "severity", "flag", "evidence", "implication", "task", "source_outputs"],
    )
    print("quality flags:", len(flags))


if __name__ == "__main__":
    main()
