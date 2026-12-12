"""Offline Russian dictation. Only --prepare may download the Vosk fallback."""
import argparse
from hashlib import file_digest
import json
import logging
import os
import re
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.request import urlopen
from zipfile import ZipFile

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

router = APIRouter(prefix="/api/v1/voice", tags=["voice"])
RATE = 16000
SECONDS = 30
MAX_BYTES = 2 * RATE * SECONDS
NAME = "vosk-model-small-ru-0.22"
CHECKSUM = "961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4"
ROOT = Path(__file__).resolve().parent / "voice-models"
ARCHIVE = ROOT / (NAME + ".zip")
MODEL = ROOT / NAME
_lock = Lock()
_decode_lock = Lock()
_model = None
GIGA = ROOT / "gigaam-v4-ctc-e2e"
GIGA_HASHES = {
    "model.int8.onnx": "0f61ec8ca69517cb68e24531c5000053b80ab84cf7071cc294571edfae493462",
    "tokens.txt": "c6a37fab667d53c37e66835c90083808daa116c3993c5e93ce518b5a3896de6e",
}
_engine = None


def giga_model():
    for name, checksum in GIGA_HASHES.items():
        with (GIGA / name).open("rb") as f:
            if file_digest(f, "sha256").hexdigest() != checksum:
                raise ValueError(f"Unexpected checksum for {name}")
    import sherpa_onnx
    return sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
        model=str(GIGA / "model.int8.onnx"), tokens=str(GIGA / "tokens.txt"),
        num_threads=3, sample_rate=RATE, feature_dim=64, provider="cpu")


def _vosk_ready(directory: Path) -> bool:
    # A missing or unreadable mount should not hide a usable local cache.
    for relative in ("am/final.mdl", "graph/Gr.fst", "graph/HCLr.fst",
                     "conf/mfcc.conf", "conf/model.conf"):
        path = directory / relative
        try:
            if not path.is_file() or not os.access(path, os.R_OK) or not path.stat().st_size:
                return False
        except OSError:
            return False
    return True


def prepare(download=False):
    """Prefer a ready read-only mount. Unpack only a verified local ZIP at runtime."""
    cache = os.getenv("PULSE_VOICE_CACHE", "").strip()
    root = Path(cache) if cache else ROOT
    target = root / NAME
    if _vosk_ready(MODEL):
        return MODEL
    if target != MODEL and _vosk_ready(target):
        return target
    cached_zip = root / ARCHIVE.name
    source = ARCHIVE if ARCHIVE.is_file() else cached_zip
    if not source.is_file() and not download:
        raise FileNotFoundError("Run python voice.py --prepare")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Stage and publish on the same filesystem, including for a Docker volume.
    with TemporaryDirectory(dir=root) as folder:
        if not source.is_file():
            source = Path(folder) / ARCHIVE.name
            url = "https://alphacephei.com/vosk/models/" + ARCHIVE.name
            with urlopen(url, timeout=120) as response, source.open("wb") as output:
                copyfileobj(response, output)
        with source.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != CHECKSUM:
                raise ValueError(f"Unexpected checksum for {ARCHIVE.name}")
        if source.parent == Path(folder):
            source = source.replace(cached_zip)
        with ZipFile(source) as archive:
            archive.extractall(folder)
        staged = Path(folder) / NAME
        if not _vosk_ready(staged):
            raise ValueError(f"Incomplete local model: {NAME}")
        try:
            staged.rename(target)
        except OSError:
            # Another process may already have published a complete model.
            if not _vosk_ready(target):
                raise
    return target


def load():
    global _model
    with _lock:
        if _model is None:
            import vosk
            vosk.SetLogLevel(-1)
            _model = vosk.Model(str(prepare()))
    return _model


def vosk_recognize(pcm: bytes):
    from vosk import KaldiRecognizer
    decoder = KaldiRecognizer(load(), RATE)
    parts = []
    for pos in range(0, len(pcm), 8000):
        if decoder.AcceptWaveform(pcm[pos:pos + 8000]):
            parts.append(json.loads(decoder.Result())["text"])
    parts.append(json.loads(decoder.FinalResult())["text"])
    return " ".join(" ".join(parts).split())


def engine():
    global _engine
    if _engine is None:
        with _lock:
            if _engine is None:
                if os.getenv("PULSE_VOICE_ENGINE") != "vosk" and GIGA.is_dir():
                    try:
                        _engine = ("gigaam-v4", giga_model())
                    except Exception:
                        logging.getLogger(__name__).warning("GigaAM unavailable, using Vosk")
                if _engine is None:
                    _engine = ("vosk", None)
    if _engine[0] == "vosk":
        load()
    return _engine


def giga_recognize(pcm: bytes, model):
    import numpy as np
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    if np.max(np.abs(samples)) < 0.0005:
        return ""
    with _decode_lock:
        stream = model.create_stream()
        stream.accept_waveform(RATE, samples)
        model.decode_stream(stream)
        return " ".join(stream.result.text.split())


def format_terms(text: str):
    # Keep ambiguous standalone words such as "питон" and "сиквел" verbatim.
    text = re.sub(r"\bэс[\s-]*к(?:ь?ю|у)[\s-]*[эе]ль?\b", "SQL", text, flags=re.I)
    if re.search(r"\b(?:запрос\w*|таблиц\w*|баз\w* данных|аналитик\w*|python)\b", text, re.I):
        text = re.sub(r"\bэскэл\b", "SQL", text, flags=re.I)
    return text


def recognize(pcm: bytes):
    name, model = engine()
    if name == "gigaam-v4":
        try:
            return format_terms(giga_recognize(pcm, model)), name
        except Exception:
            logging.getLogger(__name__).warning("GigaAM decode failed, trying Vosk")
    return format_terms(vosk_recognize(pcm)), "vosk"


@router.get("/status")
def status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        name, _ = engine()
        available = True
    except Exception:
        name = None
        available = False
    return {"available": available, "engine": name, "language": "ru", "seconds": SECONDS}


@router.post("/transcribe")
async def transcribe(request: Request, response: Response):
    """Raw mono PCM16 LE, 16 kHz. Keep audio only for the life of this request."""
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(415, "Ожидается моно PCM16 LE, 16 кГц.")
    audio = bytearray()
    async for chunk in request.stream():
        if len(audio) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Запись длиннее 30 секунд.")
        audio.extend(chunk)
    if len(audio) < RATE // 2 or len(audio) % 2:
        raise HTTPException(422, "Слишком короткая или повреждённая запись.")
    try:
        text, name = await run_in_threadpool(recognize, bytes(audio))
    except Exception:
        raise HTTPException(503, "Локальное распознавание недоступно.") from None
    response.headers["Cache-Control"] = "no-store"
    return {"text": text, "engine": name}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Подготовка локальной диктовки")
    parser.add_argument("--prepare", action="store_true", required=True, help="Скачать и проверить русскую модель Vosk")
    parser.parse_args()
    prepare(download=True)
    load()
    print(f"OK: {NAME}")
