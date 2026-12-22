"""Load the paired comparison and validate its pipeline overrides."""

from pathlib import Path

import yaml

from ..domain.models import require

PIPELINE_FIELDS = {"retriever", "planner", "context_sources"}


def load_design(path: Path) -> dict:
    matrix = yaml.safe_load(path.read_text())
    require(len(matrix["pipelines"]) == len(set(matrix["pipelines"])), "duplicate matrix pipeline")
    require(matrix["pipelines"] == list(PIPELINE_CONTRACT), "expected only a_llm_only and b_full_plaimera, in that order")
    base = yaml.safe_load((path.parent / matrix["base"]).read_text())
    pipelines = {}
    for name in matrix["pipelines"]:
        overrides = yaml.safe_load((path.parent / "pipeline" / f"{name}.yaml").read_text())
        require(isinstance(overrides, dict) and overrides.keys() <= PIPELINE_FIELDS,
                f"{name} has unsupported pipeline overrides")
        pipelines[name] = {**base, **overrides}
    return {"status": base["status"], "cases": matrix["cases"],
            "seeds": matrix["seeds"], "pipelines": pipelines}


# Names match the files in experiments/pipeline/.
PIPELINE_CONTRACT = {
    "a_llm_only": ("none", "legacy_bindings", ["task", "source"]),
    "b_full_plaimera": ("graphrag", "spl", ["task", "source", "documents", "graph", "spl"]),
}


def matrix_settings(design, case_name, protocol, seeds, model=None):
    """Resolve the exploratory matrix without changing the legacy four-method runner."""
    require(design["status"] == "planned", "only the exploratory matrix is supported")
    require(design["cases"] == [case_name], "matrix and selected case differ")
    require(list(design["pipelines"]) == list(PIPELINE_CONTRACT), "expected only a_llm_only and b_full_plaimera, in that order")
    require(not design["seeds"] or seeds == design["seeds"], "trial seeds differ from the matrix")
    settings = {}
    for name, arm in design["pipelines"].items():
        require((arm["retriever"], arm["planner"], arm["context_sources"]) == PIPELINE_CONTRACT[name],
                f"{name}: treatment differs from the two-pipeline design")
        require(arm["case"] == case_name and arm["max_attempts_per_trial"] == protocol["max_attempts"],
                "matrix case or attempt budget differs from protocol")
        require(model is None or model == arm["model"], "matrix model differs from live configuration")
        require(arm.get("procedures") is False and arm["retrieval_seeds_per_common_task"] == 14
                and arm["embedding"] == "Xenova/all-MiniLM-L6-v2"
                and (arm["bm25_weight"], arm["semantic_weight"]) == (0.6, 0.4),
                "unsupported retrieval configuration")
        settings[name] = dict(arm, retrieval=arm["retriever"], spl=arm["planner"] == "spl",
                              spl_context="spl" in arm["context_sources"], require_citations=True)
    return settings
