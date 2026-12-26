import os
import uuid
import logging
from typing import List, Dict, Any, Optional, Tuple, Set
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_FILE = os.path.join(BASE_DIR, ".env")
load_dotenv(ENV_FILE)

QDRANT_API_KEY = os.getenv("QDRANT_API_KEY", "").strip()
QDRANT_END_POINT = os.getenv("QDRANT_END_POINT", "").strip().rstrip("/")
COLLECTION_NAME = os.getenv("QDRANT_COLLECTION", "video_transcripts").strip()
QDRANT_TIMEOUT = int(os.getenv("QDRANT_TIMEOUT", "30"))

_client: Optional[QdrantClient] = None
_indexed_collections: Set[str] = set()


def get_client() -> QdrantClient:
    global _client
    if _client is None:
        if not QDRANT_END_POINT:
            raise ValueError("QDRANT_END_POINT is not configured in .env")
        logger.info(f"Connecting to Qdrant at {QDRANT_END_POINT}...")
        _client = QdrantClient(
            url=QDRANT_END_POINT,
            api_key=QDRANT_API_KEY if QDRANT_API_KEY else None,
            prefer_grpc=False,
            timeout=QDRANT_TIMEOUT
        )
    return _client


def ensure_collection(dimension: int = 1024):
    client = get_client()
    if not client.collection_exists(COLLECTION_NAME):
        logger.info(f"Creating Qdrant collection '{COLLECTION_NAME}' with vector size {dimension} (Cosine)...")
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=models.VectorParams(size=dimension, distance=models.Distance.COSINE)
        )
        _indexed_collections.discard(COLLECTION_NAME)
    else:
        logger.info(f"Qdrant collection '{COLLECTION_NAME}' exists.")

    # Ensure payload index on video_id once per process/collection creation
    if COLLECTION_NAME not in _indexed_collections:
        try:
            client.create_payload_index(
                collection_name=COLLECTION_NAME,
                field_name="video_id",
                field_schema=models.PayloadSchemaType.KEYWORD
            )
            _indexed_collections.add(COLLECTION_NAME)
        except Exception as e:
            logger.warning(f"Could not ensure payload index on 'video_id' for '{COLLECTION_NAME}': {e}")


def video_exists(video_id: str) -> Tuple[bool, Optional[str]]:
    """
    Checks if chunks with this video_id are already indexed in Qdrant.
    Returns (True, title) if found, else (False, None).
    """
    if not video_id:
        return False, None

    client = get_client()
    if not client.collection_exists(COLLECTION_NAME):
        return False, None

    try:
        res, _ = client.scroll(
            collection_name=COLLECTION_NAME,
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="video_id",
                        match=models.MatchValue(value=video_id)
                    )
                ]
            ),
            limit=1,
            with_payload=True,
            with_vectors=False
        )
        if res:
            title = res[0].payload.get("title") if res[0].payload else None
            return True, title
        return False, None
    except Exception as e:
        logger.warning(f"Error checking video existence for '{video_id}': {e}")
        return False, None


def get_all_indexed_videos() -> List[Dict[str, Any]]:
    """
    Paginates through Qdrant to list all distinct indexed videos and their metadata.
    """
    client = get_client()
    if not client.collection_exists(COLLECTION_NAME):
        return []

    videos_map: Dict[str, Dict[str, Any]] = {}
    offset = None
    page_size = 250

    while True:
        points, next_offset = client.scroll(
            collection_name=COLLECTION_NAME,
            limit=page_size,
            offset=offset,
            with_payload=True,
            with_vectors=False
        )

        for p in points:
            if not p.payload:
                continue
            v_id = p.payload.get("video_id")
            if not v_id:
                continue

            title = p.payload.get("title", "Untitled Video")
            end_sec = float(p.payload.get("end", 0.0))

            if v_id not in videos_map:
                videos_map[v_id] = {
                    "video_id": v_id,
                    "title": title,
                    "chunks_count": 0,
                    "duration_seconds": 0.0
                }

            videos_map[v_id]["chunks_count"] += 1
            if end_sec > videos_map[v_id]["duration_seconds"]:
                videos_map[v_id]["duration_seconds"] = end_sec

        if next_offset is None or not points:
            break
        offset = next_offset

    return list(videos_map.values())


def add_embeddings(embeddings: List[List[float]], metadata: List[Dict[str, Any]]):
    if not embeddings:
        logger.warning("No embeddings to add to Qdrant.")
        return

    client = get_client()
    dimension = len(embeddings[0])
    ensure_collection(dimension)

    points = []
    for vector, meta in zip(embeddings, metadata):
        point_id = str(uuid.uuid4())
        payload = dict(meta)
        points.append(
            models.PointStruct(
                id=point_id,
                vector=[float(x) for x in vector],
                payload=payload
            )
        )

    logger.info(f"Upserting {len(points)} points into Qdrant collection '{COLLECTION_NAME}'...")
    client.upsert(
        collection_name=COLLECTION_NAME,
        points=points
    )
    logger.info("Upsert completed successfully.")


def search(
    query_vector: List[float],
    top_k: int = 3,
    threshold: Optional[float] = None,
    video_id: Optional[str] = None
) -> List[Dict[str, Any]]:
    client = get_client()
    if not client.collection_exists(COLLECTION_NAME):
        logger.warning(f"Collection '{COLLECTION_NAME}' does not exist.")
        return []

    query_vector_float = [float(x) for x in query_vector]

    query_filter = None
    if video_id:
        query_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="video_id",
                    match=models.MatchValue(value=video_id)
                )
            ]
        )

    res = client.query_points(
        collection_name=COLLECTION_NAME,
        query=query_vector_float,
        query_filter=query_filter,
        limit=top_k,
        with_payload=True
    )

    results = []
    for hit in res.points:
        item = dict(hit.payload) if hit.payload else {}
        item["_score"] = float(hit.score)
        item["_distance"] = float(hit.score)
        results.append(item)

    if threshold is not None:
        return [r for r in results if r.get("_score", 0.0) >= threshold]

    return results


def save_index():
    """No-op for Qdrant as points are automatically persisted."""
    logger.info("Data automatically persisted in Qdrant.")


def load_index() -> bool:
    """Initialize Qdrant client connection and ensure collection readiness."""
    try:
        ensure_collection()
        logger.info("Qdrant client initialized and collection verified.")
        return True
    except Exception as e:
        logger.error(f"Failed to initialize Qdrant: {e}")
        return False


def check_qdrant_health() -> Tuple[bool, str]:
    """Quick connectivity check used by GET /health."""
    try:
        client = get_client()
        exists = client.collection_exists(COLLECTION_NAME)
        return True, f"Connected (collection '{COLLECTION_NAME}' exists={exists})"
    except Exception as e:
        return False, str(e)
