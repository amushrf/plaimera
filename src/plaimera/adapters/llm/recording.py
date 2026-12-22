"""Collect the exchange consumed by the run archive."""

from ...domain.ports import ModelClient


class RecordingModel:
    def __init__(self, client: ModelClient, exchange: dict):
        self.client = client
        self.exchange = exchange

    def generate_patch(self, prompt, task):
        self.exchange["generation_invoked"] = True
        try:
            return self.client.generate_patch(prompt, task)
        finally:
            self.exchange["usage"] = dict(getattr(self.client, "usage", {}))
            self.exchange["response"] = getattr(self.client, "last_response", {})
