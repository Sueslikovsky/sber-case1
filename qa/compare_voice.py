"""Same offline WAVs, two recognizers. Raw outputs, no app-level term substitutions."""
from pathlib import Path
import json
import re
import sys
import wave

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))
import voice


def words(s):
    # Compare speech, allowing Cyrillic spellings of corresponding technical words.
    s = re.sub(r"\bпитоне\b", "python", s.lower())
    s = re.sub(r"\bджаваскрипте\b", "javascript", s)
    s = re.sub(r"\bэс кью эл\b", "sql", s)
    return re.findall(r"\w+", s)


if __name__ == "__main__":
    model = voice.giga_model()
    rows = []
    for i, phrase in enumerate((ROOT / "terms-phrases.txt").read_text(encoding="utf-8").splitlines()):
        with wave.open(str(ROOT / "reports" / "terms" / f"{i}.wav"), "rb") as sound:
            assert (sound.getframerate(), sound.getnchannels(), sound.getsampwidth()) == (16000, 1, 2)
            pcm = sound.readframes(sound.getnframes())
        rows.append({"expected": phrase, "vosk": voice.vosk_recognize(pcm),
                     "gigaam": voice.giga_recognize(pcm, model)})
    scores = {engine: sum(words(row["expected"]) == words(row[engine]) for row in rows)
              for engine in ("vosk", "gigaam")}
    result = {"source": "Microsoft Irina Desktop / synthetic ru-RU", "count": len(rows),
              "phrase_matches": scores, "cases": rows}
    (ROOT / "terms-results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(scores)
