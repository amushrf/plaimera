"""A13 scoring of sealed predictions against captured verification."""

from ...domain.models import CheckStatus, Feedback, Stage

STAGES = [s.value for s in Stage]


def score_prediction(prediction: dict, observation: Feedback | dict) -> dict:
    observed = {}
    if isinstance(observation, dict):     # run_guarded returned a blocked record
        observed = {s: "UNOBSERVED" for s in STAGES}
    else:
        for s in STAGES:
            observed[s] = "UNOBSERVED"
        for r in observation.results:
            observed[r.stage.value] = r.status.value if r.status != CheckStatus.BLOCKED else "UNOBSERVED"
    rows = {}
    for s in STAGES:
        p, o = prediction["stages"][s], observed[s]
        if p == "ABSTAIN":
            rows[s] = "abstain"
        elif o == "UNOBSERVED":
            rows[s] = "unobserved"
        else:
            rows[s] = "correct" if p == o else "wrong"
    return {"change": prediction["change"], "predicted": prediction["stages"], "observed": observed,
            "score": rows}
