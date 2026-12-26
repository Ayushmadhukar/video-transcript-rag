import os
import logging
import requests

logger = logging.getLogger(__name__)

OLLAMA_GEN_URL = os.getenv("OLLAMA_GEN_URL", "http://localhost:11434/api/generate")
OLLAMA_GEN_MODEL = os.getenv("OLLAMA_GEN_MODEL", "llama3.2")
OLLAMA_GEN_TIMEOUT = int(os.getenv("OLLAMA_GEN_TIMEOUT", "120"))


def _extract_fallback_excerpt(context: str) -> str:
    """Extracts the first real transcript excerpt (not just the metadata header)."""
    if not context:
        return "No transcript context available."

    lines = [line.strip() for line in context.splitlines() if line.strip()]
    header = lines[0] if lines else ""
    body_lines = [line for line in lines[1:] if not line.startswith("[Segment ")]
    excerpt = body_lines[0] if body_lines else ""

    if len(excerpt) > 300:
        excerpt = excerpt[:300].rstrip() + "..."

    if excerpt:
        return (
            "[Exact Timestamps]: See matching segment below\n"
            f"[What is Being Taught]: (Ollama LLM unavailable — showing top transcript excerpt) {excerpt}"
        )
    return (
        "[Exact Timestamps]: See matching segment below\n"
        f"[What is Being Taught]: Ollama LLM is currently unavailable. Closest match: {header}"
    )


def generate_answer(query: str, context: str) -> str:
    # Clean ASCII prompt avoids Windows charmap codec issues
    prompt = f"""You are an expert video content assistant.
Using ONLY the transcript excerpts provided below, answer the user question in 2-3 short sentences with exact timestamps.

CRITICAL RULES:
1. State the exact discussion timestamps (start - end) from the transcript where this answer is found.
2. Provide a concise summary of what is taught or explained.
3. If the answer is not present, reply with:
I can only answer questions related to the video content.

FORMAT:
[Exact Timestamps]: <start - end>
[What is Being Taught]: <short 2-3 sentence summary>

TRANSCRIPT EXCERPTS:
{context}

USER QUESTION:
{query}
"""

    options = {
        "num_predict": 220,
        "temperature": 0.0,
    }
    cpu_threads = os.cpu_count()
    if cpu_threads:
        options["num_thread"] = cpu_threads

    try:
        r = requests.post(
            OLLAMA_GEN_URL,
            json={
                "model": OLLAMA_GEN_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": options
            },
            timeout=OLLAMA_GEN_TIMEOUT
        )
        r.raise_for_status()
        raw_response = r.json().get("response", "").strip()
        if not raw_response:
            logger.warning("Ollama returned an empty response.")
            return _extract_fallback_excerpt(context)
        return raw_response.encode("utf-8", "ignore").decode("utf-8")
    except Exception as e:
        logger.error(f"Error calling Ollama generation ({OLLAMA_GEN_URL}): {e}")
        return _extract_fallback_excerpt(context)
