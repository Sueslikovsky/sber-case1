import pytest

from interview import Answer, Interview, interview, rank


@pytest.mark.parametrize("spoken,canonical,role", [
    ("эс кью эл", "SQL", 3), ("Эскуэль", "SQL", 3), ("эс-кью-эль", "SQL", 3),
    ("эскэл", "SQL", 3),
    ("на питоне", "на Python", 14), ("Пайтон", "Python", 14),
    ("в Экселе", "в Excel", 2), ("Эксэль", "Excel", 2),
    ("джава скрипт", "JavaScript", 10), ("джаваскрипт", "JavaScript", 10),
    ("тайп-скрипт", "TypeScript", 10), ("Эйчар", "HR", 8), ("дев опс", "DevOps", 6),
])
def test_spoken_terms(spoken, canonical, role):
    profile = Interview(answers=[Answer(id="interest", text=spoken)], finish=True)
    original = Interview(answers=[Answer(id="interest", text=canonical)])
    assert rank(profile)[0] == rank(original)[0] == [role]
    assert interview(profile).profile[0].value == spoken


def test_negation_and_ambiguous_words():
    profile = Interview(answers=[Answer(id="interest", text="Не хочу джава скрипт, хочу эскуэль")])
    assert rank(profile)[:2] == ([3], {10})
    assert rank(Interview(answers=[Answer(id="goal", text="Хочу посмотреть сиквел")]))[0] == []


def test_spoken_term_triggers_clarification():
    profile = Interview(answers=[Answer(id="goal", text="Изучаю пайтон"),
                                 Answer(id="interest", text="Не люблю писать код")])
    assert interview(profile).question.id == "clarify"
