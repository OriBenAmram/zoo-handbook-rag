"""One place for the embedding model. Same model for every strategy, so only chunking differs."""
from functools import lru_cache

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"  # 384 dims, ~90 MB, runs on CPU


@lru_cache(maxsize=2)
def get_model(name: str = MODEL_NAME):
    """Load once per process (first call downloads the model to the Hugging Face cache)."""
    from sentence_transformers import SentenceTransformer  # slow import, so only when needed
    return SentenceTransformer(name, device="cpu")


def embed(texts: list[str], name: str = MODEL_NAME) -> list[list[float]]:
    """Texts -> unit-length vectors, so dot product = cosine similarity."""
    return get_model(name).encode(texts, normalize_embeddings=True, batch_size=32).tolist()


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two unit vectors (just the dot product)."""
    return sum(x * y for x, y in zip(a, b))
