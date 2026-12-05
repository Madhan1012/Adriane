"""Ariadne: reactive, simulation-based multimodal transport digital twin prototype."""

from ariadne.config import find_project_root, load_config
from ariadne.network_builder import (
    NetworkBuildResult,
    build_multimodal_network,
    build_networkx_multigraph,
    load_network_artifacts,
    save_network_artifacts,
    validate_hub_graph,
)

from ariadne.cascade import CascadeResult, run_cascade_simulation
from ariadne.cascade_lab import CascadeLabResult, run_multi_od_cascade_lab
from ariadne.cost_engine import compute_policy_costs, evaluate_cost_range
from ariadne.disruption import (
    DelaySeverityModel,
    Disruption,
    build_scripted_scenarios,
    make_edge_key,
    parse_edge_key,
    sample_random_disruptions,
)
from ariadne.evaluation import (
    export_phase4_study,
    generate_study_figures,
    rank_network_bottlenecks,
    run_backtest_suite,
)
from ariadne.optimizer_p3 import run_policy_p3_ortools
from ariadne.rerouter import PolicyRunResult, compare_policies_on_scenario, run_policy
from ariadne.sensitivity import run_sensitivity_sweep
from ariadne.shipment_generator import (
    ShipmentGenerationResult,
    build_study_region_dataset,
    extract_region_subgraph,
    generate_synthetic_shipments,
)
from ariadne.surrogate_ml2 import SurrogateEvaluationResult, train_and_evaluate_surrogate
from ariadne.verifier import VerificationResult, verify_cost_breakdown, verify_route

__all__ = [
    "CascadeResult",
    "DelaySeverityModel",
    "Disruption",
    "NetworkBuildResult",
    "PolicyRunResult",
    "ShipmentGenerationResult",
    "VerificationResult",
    "build_multimodal_network",
    "build_networkx_multigraph",
    "build_scripted_scenarios",
    "build_study_region_dataset",
    "compare_policies_on_scenario",
    "compute_policy_costs",
    "evaluate_cost_range",
    "extract_region_subgraph",
    "find_project_root",
    "generate_synthetic_shipments",
    "load_config",
    "load_network_artifacts",
    "make_edge_key",
    "parse_edge_key",
    "run_cascade_simulation",
    "run_policy",
    "run_sensitivity_sweep",
    "sample_random_disruptions",
    "save_network_artifacts",
    "validate_hub_graph",
    "verify_cost_breakdown",
    "verify_route",
]
