import os
import time
import logging
import whisper
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

# Add ffmpeg to PATH if found in common location
if os.path.exists(r"C:\ffmpeg") and r"C:\ffmpeg" not in os.environ.get("PATH", ""):
    os.environ["PATH"] += os.pathsep + r"C:\ffmpeg"

WHISPER_MODEL_NAME = os.getenv("WHISPER_MODEL", "small")
WHISPER_TASK = os.getenv("WHISPER_TASK", "translate")  # "translate" (e.g. Hindi -> English) or "transcribe"

_whisper_model = None


def get_whisper_model():
    global _whisper_model
    if _whisper_model is None:
        logger.info(f"Loading Whisper '{WHISPER_MODEL_NAME}' model on CPU...")
        _whisper_model = whisper.load_model(WHISPER_MODEL_NAME, device="cpu")
    return _whisper_model


def transcribe_audio(
    audio_path: str,
    video_title: Optional[str] = None,
    video_number: int = 1,
    task: Optional[str] = None
) -> Dict[str, Any]:
    if not audio_path or not os.path.isfile(audio_path):
        raise FileNotFoundError(f"Audio file not found for transcription: '{audio_path}'")

    effective_task = (task or WHISPER_TASK).strip().lower()
    if effective_task not in ("transcribe", "translate"):
        raise ValueError(f"Invalid Whisper task '{effective_task}'. Use 'transcribe' or 'translate'.")

    logger.info(
        f"Transcribing audio from '{audio_path}' "
        f"(title: '{video_title}', task: '{effective_task}')..."
    )
    start_time = time.time()
    model = get_whisper_model()

    result = model.transcribe(
        audio_path,
        task=effective_task,
        fp16=False,
        verbose=False
    )

    if not video_title:
        file_name = os.path.splitext(os.path.basename(audio_path))[0]
        video_title = file_name.split("_", 1)[-1] if "_" in file_name else file_name

    chunks = []
    full_text = ""

    for segment in result.get("segments", []):
        text = segment.get("text", "").strip()
        if text:
            chunk = {
                "video_number": video_number,
                "title": video_title,
                "start": round(segment["start"], 2),
                "end": round(segment["end"], 2),
                "text": text
            }
            chunks.append(chunk)
            full_text += text + " "

    elapsed = time.time() - start_time
    logger.info(f"Transcription complete: {len(chunks)} segments generated in {elapsed:.2f} seconds.")

    return {
        "title": video_title,
        "chunks": chunks,
        "full_text": full_text.strip()
    }
