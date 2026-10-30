import sys
import types

import numpy as np

from src import embeddings


def test_fastembed_encode_uses_small_batch_and_keeps_order(monkeypatch, tmp_path):
    seen = []
    module = types.ModuleType("fastembed")

    class TextEmbedding:
        def __init__(self, **kwargs):
            pass

        def embed(self, documents, batch_size=256, **kwargs):
            seen.append(batch_size)
            for i, _ in enumerate(documents):
                yield np.array([float(i + 1), 1.0], dtype="float32")

    module.TextEmbedding = TextEmbedding
    monkeypatch.setitem(sys.modules, "fastembed", module)
    monkeypatch.setattr(embeddings, "FASTEMBED_CACHE_DIR", str(tmp_path))

    out = embeddings.FastEmbedClient(model="test-model").encode(["a", "b", "c"])

    assert seen == [embeddings._FASTEMBED_BATCH_SIZE]
    assert embeddings._FASTEMBED_BATCH_SIZE <= 32
    assert out.shape == (3, 2)
    raw = np.array([[1, 1], [2, 1], [3, 1]], dtype="float32")
    assert np.allclose(out, raw / np.linalg.norm(raw, axis=1, keepdims=True))  # order kept
