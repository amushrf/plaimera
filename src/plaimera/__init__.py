"""Plaimera: AI-assisted migration of embedded firmware between platforms.

Four stages: Prepare, Retrieve, Migrate and Evaluate. Each module named aNN_*
holds one of the fifteen algorithms; registry.py maps A1 to A15 to them.

    domain/      shared records, and the interface a case implements (case_checks)
    adapters/    toolchain, bench, model endpoint, embeddings
    knowledge/   typed graph (A5), C scanner, procedure memory (A12)
    spl/         feature model and planner (A6)
    stages/      prepare (A4, artifacts), retrieve (A3),
                 migrate/generate (A7), migrate/verify (A2, A8 to A11),
                 evaluate (A13 to A15)
    pipeline.py  attempt controller (A1)

Nothing here names a protocol, a vendor stack or a board. Those belong to
cases/<group>/<case>/, together with the artifacts the case needs.
"""

__version__ = "0.4.0"
