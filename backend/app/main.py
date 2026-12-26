import os
import uuid
import hashlib
import logging
from typing import Optional
from contextlib import asynccontextmanager
import requests
from fastapi import FastAPI, UploadFile, File, Form, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

try:
    from core.vector_store import load_index, video_exists, get_all_indexed_videos, check_qdrant_health
    from core.pipeline import process_video, answer_query
    from core.input_handler import clean_title, ensure_temp_dir
except ImportError:
    from backend.core.vector_store import load_index, video_exists, get_all_indexed_videos, check_qdrant_health
    from backend.core.pipeline import process_video, answer_query
    from backend.core.input_handler import clean_title, ensure_temp_dir


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing application and verifying Qdrant connection...")
    ok = load_index()
    if not ok:
        logger.warning("Qdrant is not reachable at startup. Check /health and backend/.env.")
    yield


app = FastAPI(title="Video Transcript RAG API", lifespan=lifespan)

default_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
env_origins = os.getenv("CORS_ORIGINS", "").strip()
allowed_origins = [o.strip() for o in env_origins.split(",") if o.strip()] if env_origins else default_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AskRequest(BaseModel):
    query: Optional[str] = None
    video_id: Optional[str] = None


@app.get("/")
def root():
    return {"message": "Video Transcript RAG API is running with Qdrant vector database."}


@app.get("/health")
def health():
    qdrant_ok, qdrant_detail = check_qdrant_health()

    ollama_url = os.getenv("OLLAMA_TAGS_URL", "http://localhost:11434/api/tags")
    ollama_ok = False
    ollama_detail = ""
    try:
        r = requests.get(ollama_url, timeout=5)
        r.raise_for_status()
        models = [m.get("name") for m in r.json().get("models", [])]
        ollama_ok = True
        ollama_detail = f"Connected (models: {', '.join(models) if models else 'none'})"
    except Exception as e:
        ollama_detail = str(e)

    return {
        "status": "ok" if (qdrant_ok and ollama_ok) else "degraded",
        "qdrant": {"ok": qdrant_ok, "detail": qdrant_detail},
        "ollama": {"ok": ollama_ok, "detail": ollama_detail},
    }


@app.get("/videos")
def list_videos():
    """Returns all indexed videos and their metadata from Qdrant."""
    try:
        videos = get_all_indexed_videos()
        return {"videos": videos}
    except Exception as e:
        logger.error(f"Error fetching indexed videos from Qdrant: {e}")
        raise HTTPException(status_code=503, detail=f"Vector database unavailable: {str(e)}")


@app.post("/process")
async def process(
    file: Optional[UploadFile] = File(None),
    input_source: Optional[str] = Form(None),
    source_url: Optional[str] = Query(None, alias="input_source")
):
    effective_source = (input_source or source_url or "").strip()

    if not file and not effective_source:
        raise HTTPException(status_code=400, detail="No video file or URL provided.")

    if file:
        original_name = file.filename or "video.mp4"
        ext = os.path.splitext(original_name)[1]
        temp_dir = ensure_temp_dir()
        temp_file_path = os.path.join(temp_dir, f"temp_upload_{uuid.uuid4().hex[:8]}{ext}")
        title = clean_title(original_name)

        try:
            # Stream upload directly to disk while computing SHA-256 to avoid high RAM usage
            hasher = hashlib.sha256()
            logger.info(f"Streaming uploaded file '{original_name}' to '{temp_file_path}'...")
            with open(temp_file_path, "wb") as out_file:
                while chunk := await file.read(1024 * 1024):
                    hasher.update(chunk)
                    out_file.write(chunk)

            file_hash = f"local_{hasher.hexdigest()}"
            exists, existing_title = await run_in_threadpool(video_exists, file_hash)
            if exists:
                logger.info(f"Local file '{original_name}' (hash {file_hash}) already exists in Qdrant.")
                return {
                    "message": "This file is already indexed in the vector database.",
                    "title": existing_title or title,
                    "video_id": file_hash,
                    "chunks_count": 0,
                    "already_indexed": True
                }

            result = await run_in_threadpool(
                process_video,
                temp_file_path,
                custom_title=title,
                video_id=file_hash
            )
            return {
                "message": result.get("message", "Video processed and indexed successfully."),
                "title": result.get("title", title),
                "video_id": file_hash,
                "chunks_count": result.get("chunks_count", 0),
                "already_indexed": result.get("already_indexed", False)
            }
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error processing uploaded file: {e}")
            raise HTTPException(status_code=500, detail=f"Processing failed: {str(e)}")
        finally:
            if os.path.exists(temp_file_path):
                try:
                    os.remove(temp_file_path)
                    logger.info(f"Cleaned up temporary upload file: {temp_file_path}")
                except Exception as e:
                    logger.warning(f"Could not remove {temp_file_path}: {e}")

    else:
        try:
            logger.info(f"Processing media URL/source: {effective_source}")
            result = await run_in_threadpool(process_video, effective_source)
            return {
                "message": result.get("message", "Media processed and indexed successfully."),
                "title": result.get("title", effective_source),
                "video_id": result.get("video_id"),
                "chunks_count": result.get("chunks_count", 0),
                "already_indexed": result.get("already_indexed", False)
            }
        except Exception as e:
            logger.error(f"Error processing URL: {e}")
            raise HTTPException(status_code=500, detail=f"Processing failed: {str(e)}")


@app.post("/ask")
def ask(
    query: Optional[str] = Query(None),
    video_id: Optional[str] = Query(None),
    body: Optional[AskRequest] = None
):
    effective_query = (body.query if body and body.query else query or "").strip()
    effective_video_id = (body.video_id if body and body.video_id else video_id or "").strip() or None

    if not effective_query:
        raise HTTPException(status_code=400, detail="Query parameter is required.")

    try:
        return answer_query(effective_query, video_id=effective_video_id)
    except Exception as e:
        logger.error(f"Error answering query: {e}")
        raise HTTPException(status_code=500, detail=f"Query failed: {str(e)}")
