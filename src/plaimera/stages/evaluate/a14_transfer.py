"""A14 scoring of reviewed bindings for declared concepts."""


def score_transfer(concepts: list[str], bindings: dict[str, list[bool]]) -> dict:
    covered = [concept for concept in concepts if bindings[concept]]
    reviewed = sum(any(bindings[concept]) for concept in covered)
    return {"concepts": len(concepts), "with_binding": len(covered), "reviewed": reviewed,
            "missing": [concept for concept in concepts if concept not in covered]}
