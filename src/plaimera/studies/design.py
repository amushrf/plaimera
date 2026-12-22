"""Load the paired comparison and validate its pipeline overrides."""

from pathlib import Path

import yaml

from ..domain.models import Blocked, require

PIPELINE_FIELDS = {"retriever", "planner", "context_sources"}


def load_design(path: Path) -> dict:
    def read_mapping(file: Path) -> dict:
        try:
            data = yaml.safe_load(file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            raise Blocked(f"cannot load {file}: {exc}") from exc
        require(isinstance(data, dict), f"{file} must contain a YAML mapping")
        return data

    matrix = read_mapping(path)
    require("arms" not in matrix, "replace the obsolete arms key with pipelines in " + str(path))
    require(isinstance(matrix.get("pipelines"), list) and
            all(isinstance(name, str) for name in matrix["pipelines"]),
            f"{path} requires a pipelines list")
    require(isinstance(matrix.get("base"), str) and matrix["base"].strip(),
            f"{path} requires a base file")
    require(isinstance(matrix.get("seeds"), list), f"{path} requires a seeds list")
    require(len(matrix["pipelines"]) == len(set(matrix["pipelines"])), "duplicate matrix pipeline")
    require(matrix["pipelines"] == list(PIPELINE_CONTRACT), "expected only a_llm_only and b_full_plaimera, in that order")
    base = read_mapping(path.parent / matrix["base"])
    require(isinstance(base.get("case"), str) and matrix.get("cases") == [base["case"]],
            "matrix cases must match the case ID in the base file")
    require("status" in base, "missing study status in the base file")
    pipelines = {}
    for name in matrix["pipelines"]:
        overrides = read_mapping(path.parent / "pipeline" / f"{name}.yaml")
        require(overrides.keys() <= PIPELINE_FIELDS,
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
