"""Generation: one prompt -> one model reply (raw JSON text) + token usage.

Any object with `generate(prompt) -> Generation` works as a generator; the real one is
ClaudeGenerator. Unit tests use a keyword mock in tests/ (never for reported results).
"""
from dataclasses import dataclass

from src.domain import CATEGORIES
from src.generation_config import EFFORT, MAX_TOKENS, MODEL, PRICE_IN, PRICE_OUT

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": list(CATEGORIES)},
        "confidence": {"type": "number"},
        "answer": {"type": "string"},
        "cited_chunk_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["category", "confidence", "answer", "cited_chunk_ids"],
    "additionalProperties": False,
}


@dataclass
class Generation:
    raw_text: str
    input_tokens: int
    output_tokens: int
    model: str
    stop_reason: str


def cost_usd(input_tokens: int, output_tokens: int) -> float:
    """Price of one call in USD."""
    return (input_tokens * PRICE_IN + output_tokens * PRICE_OUT) / 1_000_000


class ClaudeGenerator:
    """Calls the Anthropic Messages API with structured outputs (the reply must match OUTPUT_SCHEMA)."""

    def __init__(self, model: str = MODEL, schema: dict | None = None):
        import anthropic  # only needed for real runs
        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment / .env
        self.model = model
        self.schema = schema or OUTPUT_SCHEMA  # the judge passes its own schema

    def generate(self, prompt: dict) -> Generation:
        r = self.client.messages.create(
            model=self.model,
            max_tokens=MAX_TOKENS,
            system=prompt["system"],
            messages=[{"role": "user", "content": prompt["user"]}],
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": self.schema}},
        )
        text = "".join(b.text for b in r.content if b.type == "text")  # refusal / max_tokens: may be empty
        return Generation(text, r.usage.input_tokens, r.usage.output_tokens, r.model, r.stop_reason or "")
