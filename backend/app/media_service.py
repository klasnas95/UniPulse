"""Обработка медиа-обращений для UniPulse:
- локальное распознавание русской речи из голосовых Telegram (faster-whisper int8 + резерв SpeechRecognition);
- безопасное сохранение фотографий поломок (JPEG <= 1280px) и опциональное описание поломки через Vision LLM."""

from __future__ import annotations

import base64
import io
import logging
import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageOps

from .config import DATA_DIR, LLMSettings

logger = logging.getLogger("unipulse.media")

UPLOADS_DIR = DATA_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

_WHISPER_LOCK = threading.Lock()
_WHISPER_MODEL: Any = None


def _get_whisper_model() -> Any:
    """Ленивая загрузка локальной модели faster-whisper (base, int8 CPU — ~145 МБ, 152-ФЗ)."""
    global _WHISPER_MODEL
    if _WHISPER_MODEL is not None:
        return _WHISPER_MODEL
    with _WHISPER_LOCK:
        if _WHISPER_MODEL is not None:
            return _WHISPER_MODEL
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]

        logger.info("Loading local faster-whisper 'base' (int8, CPU) for Russian voice intake...")
        _WHISPER_MODEL = WhisperModel("base", device="cpu", compute_type="int8")
        logger.info("faster-whisper 'base' loaded.")
        return _WHISPER_MODEL


def _convert_audio_to_wav(src_bytes: bytes, ext: str = ".ogg") -> Path:
    """Конвертирует аудио (.ogg/.oga/.mp3/.m4a/.wav) в 16kHz mono WAV (без утечки файловых дескрипторов на Windows)."""
    safe_ext = ext if ext.startswith(".") else f".{ext}"
    tmp_dir = Path(tempfile.gettempdir())
    token = uuid.uuid4().hex[:12]
    tmp_in = tmp_dir / f"unipulse_in_{token}{safe_ext}"
    tmp_wav = tmp_dir / f"unipulse_wav_{token}.wav"
    tmp_in.write_bytes(src_bytes)

    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        try:
            proc = subprocess.run(
                [ffmpeg_bin, "-y", "-i", str(tmp_in), "-ac", "1", "-ar", "16000", str(tmp_wav)],
                capture_output=True,
                timeout=25,
                check=False,
            )
            if proc.returncode == 0 and tmp_wav.exists() and tmp_wav.stat().st_size > 100:
                tmp_in.unlink(missing_ok=True)
                return tmp_wav
        except Exception as exc:
            logger.warning("ffmpeg conversion failed: %s", exc)

    # Если это уже WAV или нет ffmpeg — передаём исходник напрямую (faster-whisper декодирует через PyAV)
    tmp_wav.unlink(missing_ok=True)
    return tmp_in


def transcribe_voice_bytes(audio_bytes: bytes, filename: str = "voice.ogg") -> tuple[str, str]:
    """Расшифровывает русскую голосовую жалобу. Возвращает (текст, движок)."""
    if not audio_bytes:
        raise ValueError("Пустой аудиофайл.")

    ext = Path(filename).suffix.lower() or ".ogg"
    audio_path = _convert_audio_to_wav(audio_bytes, ext=ext)

    try:
        # 1. Локальный faster-whisper (оффлайн, 152-ФЗ) — передаём float32-массив из WAV (минуя несовместимость PyAV 19)
        try:
            import numpy as np
            from scipy.io import wavfile

            model = _get_whisper_model()
            audio_input: Any = str(audio_path)
            if audio_path.suffix.lower() == ".wav":
                sr_rate, pcm = wavfile.read(str(audio_path))
                if pcm.ndim > 1:
                    pcm = pcm.mean(axis=1)
                if np.issubdtype(pcm.dtype, np.integer):
                    pcm = pcm.astype(np.float32) / float(np.iinfo(pcm.dtype).max)
                else:
                    pcm = pcm.astype(np.float32)
                if sr_rate == 16000:
                    audio_input = pcm
            segments, _info = model.transcribe(
                audio_input,
                language="ru",
                beam_size=1,
                vad_filter=False,
            )
            text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
            if text:
                return text, "faster-whisper:base"
        except Exception as exc:
            logger.warning("faster-whisper failed (%s), trying SpeechRecognition fallback...", exc)

        # 2. Резервный движок SpeechRecognition (если аудио уже WAV)
        if audio_path.suffix.lower() == ".wav":
            try:
                import speech_recognition as sr  # type: ignore[import-not-found]

                rec = sr.Recognizer()
                with sr.AudioFile(str(audio_path)) as source:
                    audio_data = rec.record(source)
                text = str(rec.recognize_google(audio_data, language="ru-RU")).strip()
                if text:
                    return text, "speech_recognition:ru-RU"
            except Exception as exc:
                logger.warning("SpeechRecognition fallback failed: %s", exc)

        raise RuntimeError("Не удалось распознать речь. Попробуйте сказать чуть громче или написать текстом.")
    finally:
        try:
            audio_path.unlink(missing_ok=True)
        except OSError:
            pass


def save_uploaded_photo(image_bytes: bytes) -> tuple[str, Path, bytes]:
    """Проверяет, сжимает (<= 1280px JPEG) и сохраняет фото поломки. Возвращает (url_path, disk_path, jpeg_bytes)."""
    if not image_bytes:
        raise ValueError("Пустой файл изображения.")
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        elif img.mode == "L":
            img = img.convert("RGB")
        img.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=82, optimize=True)
        jpeg_bytes = out.getvalue()
    except Exception as exc:
        raise ValueError(f"Некорректное изображение: {exc}") from exc

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"photo_{uuid.uuid4().hex[:12]}.jpg"
    disk_path = UPLOADS_DIR / fname
    disk_path.write_bytes(jpeg_bytes)
    return f"/api/uploads/{fname}", disk_path, jpeg_bytes


def describe_photo_with_llm(jpeg_bytes: bytes, settings: LLMSettings, caption: str = "") -> str:
    """Опционально описывает неисправность на фото (1 предложение по-русски) через Vision API, с безопасным фоллбэком."""
    if not settings.cloud_api_key.strip() or not settings.cloud_api_base_url.strip():
        return ""
    b64 = base64.b64encode(jpeg_bytes).decode("ascii")
    prompt = (
        "Кратко (1 предложение, до 18 слов, на русском) опиши техническую или бытовую неисправность "
        "в университете на этом фото. Без приветствий и домыслов."
    )
    if caption.strip():
        prompt += f" Подпись автора: «{caption.strip()[:200]}»."

    payload = {
        "model": settings.cloud_api_model,
        "temperature": 0.1,
        "max_tokens": 120,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            }
        ],
    }
    try:
        base = settings.cloud_api_base_url.rstrip("/")
        with httpx.Client(timeout=12.0) as client:
            resp = client.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {settings.cloud_api_key.strip()}"},
                json=payload,
            )
            if resp.status_code == 200:
                content = resp.json()["choices"][0]["message"]["content"]
                if isinstance(content, str):
                    return content.strip().strip("«»\"'")[:240]
    except Exception as exc:
        logger.debug("Vision photo description skipped: %s", exc)
    return ""
