import os
import logging
import requests
import pandas as pd

logger = logging.getLogger(__name__)

OLLAMA_EMBED_URL = os.getenv("OLLAMA_EMBED_URL", "http://localhost:11434/api/embeddings")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "bge-m3")
OLLAMA_EMBED_TIMEOUT = int(os.getenv("OLLAMA_EMBED_TIMEOUT", "60"))


def create_embedding(text: str):
    if not text or not text.strip():
        raise ValueError("Cannot create embedding for empty text.")

    try:
        r = requests.post(
            OLLAMA_EMBED_URL,
            json={
                "model": OLLAMA_EMBED_MODEL,
                "prompt": text
            },
            timeout=OLLAMA_EMBED_TIMEOUT
        )
        r.raise_for_status()
    except requests.exceptions.ConnectionError as e:
        raise RuntimeError(
            f"Cannot connect to Ollama at {OLLAMA_EMBED_URL}. "
            "Make sure Ollama is running ('ollama serve') and the "
            f"'{OLLAMA_EMBED_MODEL}' model is available."
        ) from e
    except requests.exceptions.Timeout as e:
        raise RuntimeError(
            f"Ollama embedding request timed out after {OLLAMA_EMBED_TIMEOUT}s."
        ) from e
    except requests.exceptions.HTTPError as e:
        raise RuntimeError(
            f"Ollama embedding request failed ({r.status_code}): {r.text}"
        ) from e

    payload = r.json()
    embedding = payload.get("embedding")
    if not embedding:
        raise RuntimeError(
            f"Ollama response did not include an 'embedding' field: {payload}"
        )
    return embedding


def generate_embeddings(chunks):
    data = []
    for idx, chunk in enumerate(chunks):
        logger.info(f"Embedding chunk {idx + 1}/{len(chunks)}")
        embedding = create_embedding(chunk["text"])

        data.append({
            "video_number": chunk["video_number"],
            "title": chunk["title"],
            "start": chunk["start"],
            "end": chunk["end"],
            "text": chunk["text"],
            "embedding": embedding
        })

    return pd.DataFrame(data)
