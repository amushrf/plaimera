"""Replay author-written fixtures or captured model responses."""
from __future__ import annotations

import json
import pathlib

from ...domain.models import Patch, Task, require, sha256_bytes


class RecordedModel:
    def __init__(self, path: pathlib.Path):
        data = json.loads(pathlib.Path(path).read_text())
        self.info = dict(data["model"])
        self.info["sha256"] = sha256_bytes(pathlib.Path(path).read_bytes())[:16]
        self._patches = {(p["step"], p["attempt"]): p for p in data["patches"]}

    def generate_patch(self, prompt: str, task: Task) -> Patch:
        p = self._patches.get((task.step.id, task.attempt))
        require(p is not None, f"recorded model has no patch for {task.step.id} attempt {task.attempt}")
        return Patch.from_dict(p, task.step.id, task.attempt, raw=json.dumps(p))


class ReplayModel:
    """Replay captured successful calls by exact prompt, step and attempt."""

    def __init__(self, run_dir: pathlib.Path):
        self.info = {"kind": "response_replay", "source_run": run_dir.name}
        self._calls = {}
        for call in sorted((run_dir / "calls").glob("*/metadata.json")):
            metadata = json.loads(call.read_text())
            patch = metadata.get("patch")
            prompt = call.parent / "prompt.txt"
            if patch is None or not prompt.is_file():
                continue
            require((metadata.get("model") or {}).get("kind") in ("llama_cpp", "ollama"),
                    "response replay requires live model calls")
            key = (patch["step"], patch["attempt"], sha256_bytes(prompt.read_bytes()))
            require(key not in self._calls, "duplicate captured model call")
            self._calls[key] = (patch, call.parent / "model-response.json", metadata["usage"])
        require(self._calls, "archive has no captured successful model calls")

    def generate_patch(self, prompt: str, task: Task) -> Patch:
        key = (task.step.id, task.attempt, sha256_bytes(prompt.encode()))
        require(key in self._calls, "captured response does not match the current model request")
        patch, response, self.usage = self._calls[key]
        self.last_response = json.loads(response.read_text()) if response.is_file() else {}
        return Patch.from_dict(patch, task.step.id, task.attempt)
