"""The four research questions, word for word, with a guard against edits.

Source of the wording: section 3.2.1 of the methodology chapter draft of
28 October 2026, which quotes the approved proposal. Cross-checked against the supplied
Body.tex (lines 228–231). RQ3 keeps the en dash of the original.

Instruments are attached to questions here, never the other way round: a new
measurement may be added for a question, but the questions are fixed.
"""
from __future__ import annotations

import hashlib

RESEARCH_QUESTIONS = {
    "RQ1": ("To what extent does the proposed AI-assisted SPL framework reduce the manual "
            "engineering effort (measured in time and code modifications) required for migrating "
            "legacy firmware compared to traditional manual migration methods?"),
    "RQ2": ("How accurately can an agentic AI framework utilizing GraphRAG bridge the semantic gap "
            "between hardware datasheets and legacy source code to recommend functionally "
            "equivalent API replacements?"),
    "RQ3": ("How does the complexity of hardware–software coupling affect the performance of "
            "the proposed AI-assisted migration framework in preserving system behavior?"),
    "RQ4": ("To what extent can the proposed SPL-based framework support incremental migration by "
            "enabling the coexistence of legacy and modern firmware components during system "
            "evolution?"),
}

WORDING_SHA256 = "277fbf195e5c18fad08f3521c220bd1c5ae4e23c5b333872a2212cbd91a6a3e7"

# Operational scope only. Preserve the four approved questions and their digest.
CASE_RQ4 = "Can Plaimera migrate the BLE service incrementally without changing the shared application code?"

# instrument -> (questions it serves, what it adds)
INSTRUMENT_TO_RQ = {
    "effort": (("RQ1",), "matched active human minutes and human edits in manual and assisted sessions"),
    "decisions": (("RQ2",), "reviewed first-call dependency and API recommendations across the case"),
    "document_ranking": (("RQ2",), "ranked SDK passages before graph expansion and mandatory packing"),
    "coupling": (("RQ3",), "first-attempt host checks and repair counts by reviewed coupling descriptors"),
    "incremental": (("RQ4",), "scoped checks on distinct revisions and independent endpoint verification under a fixed edit policy"),
    "refinement": (("RQ1", "RQ3"), "attempts, repairs, first-attempt acceptance and failures by "
                                   "verification stage, per step and per mapping type"),
    "contrast": (("RQ1", "RQ2"), "paired differences between methods on the same task and seed, "
                                 "with exact tests and intervals"),
    "retrieval": (("RQ2",), "whether the evidence a step needs was retrieved, separately from "
                            "whether the model used it"),
    "sufficiency": (("RQ2", "RQ3"), "whether weak retrieval predicts a rejected first attempt"),
    "alignment": (("RQ2", "RQ3"), "how far apart the legacy and target descriptions of one concept "
                                  "are, per mapping type"),
    "coexistence": (("RQ4",), "scope acceptances, including any that reuse the same code"),
}


def wording_digest() -> str:
    text = "\n".join(f"{k}. {v}" for k, v in sorted(RESEARCH_QUESTIONS.items()))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_wording() -> None:
    """Raise if any research question has been edited since the digest was recorded."""
    if wording_digest() != WORDING_SHA256:
        raise AssertionError("research question wording changed; the questions are fixed by the "
                             "approved proposal. Restore the text or record a supervisor-approved "
                             "change by updating WORDING_SHA256 deliberately.")
    for name, (questions, _) in INSTRUMENT_TO_RQ.items():
        unknown = [q for q in questions if q not in RESEARCH_QUESTIONS]
        if unknown or not questions:
            raise AssertionError(f"instrument {name} is not tied to a research question")
