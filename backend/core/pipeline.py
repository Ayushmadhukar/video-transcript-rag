import os
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

try:
    from core.ingestion import transcribe_audio
    from core.chunking import merge_chunks
    from core.embedding import generate_embeddings, create_embedding
    from core.retrieval import retrieve
    from core.generation import generate_answer
    from core.input_handler import handle_input, is_url, compute_url_id, clean_title
    from core.vector_store import add_embeddings, video_exists
except ImportError:
    from backend.core.ingestion import transcribe_audio
    from backend.core.chunking import merge_chunks
    from backend.core.embedding import generate_embeddings, create_embedding
    from backend.core.retrieval import retrieve
    from backend.core.generation import generate_answer
    from backend.core.input_handler import handle_input, is_url, compute_url_id, clean_title
    from backend.core.vector_store import add_embeddings, video_exists


def format_time(seconds: float) -> str:
    try:
        sec = max(0, float(seconds))
        m = int(sec // 60)
        s = int(sec % 60)
        return f"{m:02d}:{s:02d}"
    except Exception:
        return f"{seconds}s"


def process_video(
    input_source: str,
    video_number: int = 1,
    custom_title: Optional[str] = None,
    video_id: Optional[str] = None
) -> Dict[str, Any]:
    logger.info(f"Starting pipeline for input source: {input_source}")

    # 1. Zero-network fast deduplication check for URLs using deterministic ID
    if is_url(input_source):
        candidate_id = video_id or compute_url_id(input_source)
        exists, existing_title = video_exists(candidate_id)
        if exists:
            logger.info(f"URL media '{candidate_id}' is already indexed in Qdrant. Skipping download.")
            return {
                "status": "already_exists",
                "message": "This video URL is already indexed in the vector database.",
                "title": existing_title or custom_title or input_source,
                "video_id": candidate_id,
                "chunks_count": 0,
                "already_indexed": True
            }
        video_id = candidate_id

    # 2. Fast deduplication check for local media if video_id (hash) provided
    elif video_id:
        exists, existing_title = video_exists(video_id)
        if exists:
            logger.info(f"Media '{video_id}' is already indexed in Qdrant. Skipping processing.")
            return {
                "status": "already_exists",
                "message": "This media file is already indexed in the vector database.",
                "title": existing_title or custom_title or clean_title(input_source),
                "video_id": video_id,
                "chunks_count": 0,
                "already_indexed": True
            }

    audio_path = None
    is_temp_audio = False
    try:
        audio_path, extracted_title, resolved_video_id, is_temp_audio = handle_input(
            input_source, file_hash=video_id
        )
        final_video_id = video_id or resolved_video_id
        video_title = custom_title or extracted_title

        # Secondary check in case hash/ID was resolved during handle_input
        exists, existing_title = video_exists(final_video_id)
        if exists:
            logger.info(f"Media '{final_video_id}' is already indexed. Skipping transcription.")
            return {
                "status": "already_exists",
                "message": "This media file is already indexed in the vector database.",
                "title": existing_title or video_title,
                "video_id": final_video_id,
                "chunks_count": 0,
                "already_indexed": True
            }

        data = transcribe_audio(audio_path, video_title=video_title, video_number=video_number)
        raw_chunks = data.get("chunks", [])

        if not raw_chunks:
            logger.warning("No speech segments were transcribed from the input media.")
            return {
                "status": "warning",
                "message": "No audible speech segments detected in media.",
                "title": video_title,
                "video_id": final_video_id,
                "chunks_count": 0,
                "already_indexed": False
            }

        merged_chunks = merge_chunks(raw_chunks)
        df = generate_embeddings(merged_chunks)

        embeddings = df["embedding"].tolist()
        metadata = []
        for _, row in df.iterrows():
            metadata.append({
                "video_id": final_video_id,
                "text": row["text"],
                "title": row["title"],
                "start": row["start"],
                "end": row["end"],
                "video_number": row.get("video_number", video_number)
            })

        add_embeddings(embeddings, metadata)
        logger.info(f"Successfully processed and stored {len(merged_chunks)} chunks in Qdrant for '{video_title}'.")

        return {
            "status": "success",
            "message": "Video processed and indexed successfully.",
            "title": video_title,
            "video_id": final_video_id,
            "chunks_count": len(merged_chunks),
            "already_indexed": False
        }

    finally:
        # Only remove temporary audio files explicitly created by handle_input
        if is_temp_audio and audio_path and os.path.exists(audio_path):
            try:
                os.remove(audio_path)
                logger.info(f"Cleaned up temporary audio: {audio_path}")
            except Exception as e:
                logger.warning(f"Could not remove temporary audio {audio_path}: {e}")


def answer_query(query: str, video_id: Optional[str] = None) -> Dict[str, Any]:
    logger.info(f"Answering query: '{query}' (video_id: {video_id})")
    query_embedding = create_embedding(query)
    retrieved = retrieve(query_embedding, video_id=video_id)

    if not retrieved:
        return {
            "video_title": "N/A",
            "timestamp": "N/A",
            "answer": "I can only answer questions related to the video content.",
            "segments": []
        }

    context_parts = []
    formatted_segments = []

    for idx, item in enumerate(retrieved):
        start_s = item.get("start", 0)
        end_s = item.get("end", 0)
        start_fmt = format_time(start_s)
        end_fmt = format_time(end_s)
        text = item.get("text", "").strip()
        title = item.get("title", "Video")

        segment_header = f"[Segment {idx + 1} | Video: '{title}' | Timestamps: {start_fmt} - {end_fmt} ({start_s}s - {end_s}s)]"
        context_parts.append(f"{segment_header}\n{text}")

        formatted_segments.append({
            "start": start_s,
            "end": end_s,
            "start_formatted": start_fmt,
            "end_formatted": end_fmt,
            "title": title,
            "text": text,
            "score": item.get("_score")
        })

    context = "\n\n".join(context_parts)
    answer = generate_answer(query, context)
    top_row = retrieved[0]
    top_start = format_time(top_row.get("start", 0))
    top_end = format_time(top_row.get("end", 0))
    top_ts_str = f"{top_start} - {top_end} ({top_row.get('start', 0)}s - {top_row.get('end', 0)}s)"

    return {
        "video_title": top_row.get("title", "Video"),
        "timestamp": top_ts_str,
        "answer": answer,
        "segments": formatted_segments
    }
