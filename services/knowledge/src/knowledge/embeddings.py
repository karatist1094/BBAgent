from functools import lru_cache
from typing import Any

from knowledge.config import settings


@lru_cache(maxsize=1)
def _model() -> Any | None:
    if not settings.embedding_model_path:
        return None
    # Optional packages are imported only when a local model is explicitly configured.
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(
        settings.embedding_model_path,
        local_files_only=True,
        trust_remote_code=False,
    )


def embed_text(text: str) -> list[float] | None:
    model = _model()
    if model is None:
        return None
    import numpy as np

    vector = model.encode(
        text,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    if vector.shape != (384,):
        raise ValueError(f"Expected a 384-dimensional local embedding, got {vector.shape}")
    return np.asarray(vector, dtype=np.float32).tolist()
