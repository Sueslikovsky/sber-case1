import voice
from interview import Answer, Interview
from trajectory import _experience


def test_terms():
    assert voice.format_terms("запрос на эскэл") == "запрос на SQL"
    assert voice.format_terms("эс кью эл и Python") == "SQL и Python"
    assert voice.format_terms("питон и сиквел") == "питон и сиквел"
    assert voice.format_terms("эскэл") == "эскэл"


def test_terms_in_skills():
    def experience(text):
        return _experience(Interview(answers=[Answer(id="experience", text=text)]))
    original = experience("Писал запросы на SQL и делал отчёты в Excel")
    assert original[0]
    assert experience("Писал запросы на эс кью эл и делал отчёты в Экселе") == original


def test_switch_on_failure(monkeypatch):
    monkeypatch.setattr(voice, "_engine", ("gigaam-v4", object()))
    monkeypatch.setattr(voice, "vosk_recognize", lambda pcm: "локально")
    assert voice.recognize(b"\x01\x10" * 8000) == ("локально", "vosk")


def test_no_fallback_on_silence(monkeypatch):
    monkeypatch.setattr(voice, "_engine", ("gigaam-v4", object()))
    assert voice.recognize(bytes(32000)) == ("", "gigaam-v4")
