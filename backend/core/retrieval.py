import os
import logging
from typing import Optional, List, Dict, Any

try:
    from core.vector_store import search
except ImportError:
    from backend.core.vector_store import search

logger = logging.getLogger(__name__)

DEFAULT_MIN_SCORE = float(os.getenv("MIN_SIMILARITY_THRESHOLD", "0.30"))


def retrieve(
    query_embedding: List[float],
    top_k: int = 3,
    video_id: Optional[str] = None,
    threshold: Optional[float] = DEFAULT_MIN_SCORE
) -> Optional[List[Dict[str, Any]]]:
    results = search(query_embedding, top_k=top_k, threshold=threshold, video_id=video_id)
    if not results:
        logger.info(f"retrieve: no results found above threshold={threshold} (video_id: {video_id})")
        return None

    scores = [r.get("_score") for r in results]
    logger.info(f"retrieve: found {len(results)} results for video_id='{video_id}'; scores={scores}")
    return results
