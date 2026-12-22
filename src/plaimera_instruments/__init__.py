"""Instruments: measurements added around the A1 to A15 pipeline.

Nothing in this package changes what the pipeline does. The modules read run
archives, the method-evaluation table and the case knowledge, and report
measures that the research questions call for. The single exception is
retrieval.RrfRetriever, an alternative ranking that is used only when someone
selects it explicitly; it is not one of the methods in a15_evaluation.METHODS.

The techniques come from two NVIDIA DLI workshops:

  "Building RAG Agents with LLMs"
      labelled retrieval metrics, reciprocal rank fusion, retrieval
      sufficiency (the abstention question), small-sample pass probabilities
  "Generative AI with Diffusion Models", by analogy only
      refinement trajectories (attempts as denoising steps), paired
      conditioned/unconditioned contrasts (classifier-free guidance),
      contrastive alignment of paired texts (CLIP)

docs/07_instruments.md states for every instrument which research question it
serves and what it cannot show.
"""
from .questions import RESEARCH_QUESTIONS, INSTRUMENT_TO_RQ, check_wording  # noqa: F401
