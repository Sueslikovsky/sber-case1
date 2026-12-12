"""Run five synthetic Russian WAVs through the same HTTP route as the UI."""
from pathlib import Path
from importlib.util import find_spec
import json
import re
import sys
from unittest import SkipTest
import wave

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))
from voice import ARCHIVE, MAX_BYTES, MODEL, RATE, router  # noqa: E402

app = FastAPI()
app.include_router(router)
route = "/api/v1/voice/transcribe"
headers = {"Content-Type": "application/octet-stream"}


def test_voice():
    phrases = (ROOT / "voice-phrases.txt").read_text(encoding="utf-8").splitlines()
    assert len(set(phrases)) == len(phrases) == 5
    ready = find_spec("vosk") and (ARCHIVE.is_file() or MODEL.is_dir())
    if not ready or not (ROOT / "reports" / "voice" / "0.wav").is_file():
        message = "Prepare the optional Vosk model and fixtures as described in qa/VOICE.md."
        if __name__ == "__main__":
            raise SystemExit(message)
        raise SkipTest(message)
    results = []
    with TestClient(app) as client:
        status = client.get("/api/v1/voice/status").json()
        assert status["available"]
        for index, phrase in enumerate(phrases):
            with wave.open(str(ROOT / "reports" / "voice" / f"{index}.wav"), "rb") as sound:
                assert (sound.getframerate(), sound.getnchannels(), sound.getsampwidth()) == (RATE, 1, 2)
                pcm = sound.readframes(sound.getnframes())
            response = client.post(route, content=pcm, headers=headers)
            assert response.headers["Cache-Control"] == "no-store"
            assert response.status_code == 200
            text = response.json()["text"]
            assert response.json()["engine"] == status["engine"]
            words = lambda t: re.findall(r"\w+", t.casefold())
            results.append({"expected": phrase, "actual": text, "exact": words(text) == words(phrase)})
            print(phrase, "->", text)
        assert client.post(route, content=b"bad").status_code == 415
        assert client.post(route, content=b"x", headers=headers).status_code == 422
        assert client.post(route, content=bytes(MAX_BYTES + 2), headers=headers).status_code == 413
        assert client.post(route, content=bytes(2 * RATE), headers=headers).json()["text"] == ""
    score = sum(row["exact"] for row in results)
    data = {"model": status["engine"], "source": "Windows SpeechSynthesizer ru-RU", "exact": score, "cases": results}
    (ROOT / "voice-results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Exact matches: {score}/5")
    assert score == 5, "Inspect qa/voice-results.json for recognition errors"


if __name__ == "__main__":
    test_voice()
