# Ariadne

**Status: scoping and specification. Nothing is built yet.**

Ariadne is a reactive, simulation-based mini digital twin of a multimodal transport network. It simulates disruption cascades, reroutes affected shipments, verifies alternatives, and produces itemised cost breakdowns versus doing nothing.

- Spec: [`docs/SPEC.md`](docs/SPEC.md)
- Naming: "simulation-based digital twin prototype" (no live synchronisation).
- Core pipeline: `delay reported -> cascade simulation -> rerouting -> verification -> cost breakdown`.
