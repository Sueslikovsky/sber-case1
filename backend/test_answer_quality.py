"""Input quality checks use synthetic answers; no external model or database."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from interview import Answer, Interview, input_error, interview


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(main.provider, "credentials", "")
    monkeypatch.setattr(main.provider, "access_token", "")
    monkeypatch.setattr(main.app.state.coach, "local", "")
    monkeypatch.delenv("PULSE_CABINET_POSTGRES",raising=False)
    monkeypatch.setenv("PULSE_CABINET_DB",str(tmp_path/"qa.sqlite"))


def both_sides(block):
    for bad in block:
        for combination in (bad, bad+" люблю дизайн", "Я за SQL "+bad,
                            "Я за SQL ; "+bad+" ; изучаю Python"):
            hint=input_error(combination,"interest")
            assert hint and bad not in hint, (bad,combination,hint)


def test_refuse_abuse_including_separated_scripts_and_marks():
    both_sides(["ИдИоТ","ДЕБИЛ","д-е-б-и-л","д Е б И л","и д и о т","дeбиЛ","иди0т",
                "и_d_и_о_т","ИдИ\u200bОТ","деб*л","ДЕБИЛЫ","хо\u0301роший ты идиот",
                "д . е . б . и . л", "ДеБииИиЛ","ИДИОТКА","и.д.и.о.т","дyрaк","тупой бот",
                "мудак","м*дак","с у к а","долбоёб","ЗАТКНИСЬ","пошёл на хуй","x*yй","х*й","T У П О Й",
                "IDIOT","f.u.c.k","f u c k","d e b i l","аsshole","б.л.я.т.ь","ПиЗдЕц"])


def test_identify_local_noise_even_next_to_complete_text():
    both_sides(["фываыва","ФЫВА","йцукен","qwerty","ф ы в а","ф.ы.в.а","a s d f","asdf",
                "аааааа","йцукЙЦУК","123123","фывыфыв","фвфвфв","бла бла бла",
                "ахахаха","мне плевать","проверка связи","###","@@@","&&&&","чцжжщзм","lorem ipsum","абракадабра","а а а а"])
    for phrase in ("лол", "какая разница", "проверка связи", "это бред", "тестовое сообщение", "мне плевать"):
        assert input_error(phrase+", люблю SQL","interest")
        assert input_error("Я люблю SQL. "+phrase,"interest")


def test_no_fragments_and_no_unfinished_sentences():
    for text in ("я", "ага", "мне", "хочу", "я хочу", "я хочу стать", "потому что",
                 "например", "мне нравится", "хочу работать с", "Я люблю", "Планирую…",
                 "разработка и", "Я хочу. Аналитика", "Я люблю SQL. Я хочу", "SQL, хочу",
                 "Планирую\nРабота с SQL", "Я хочу; нравится SQL", "Дизайн, потому что",
                 "Я хочу, мне интересен Python", "Я хочу, люблю SQL", "Python, я хочу"):
        assert input_error(text,"interest"), text
    assert not input_error("Моя цель. Я хочу работать в команде. запасной режим","goal")
    assert input_error("Моя цель. Я хочу","goal")
    assert input_error("Люблю математику. Моя цель","goal")
    assert input_error("Есть","experience")
    assert input_error("Выбрать","goal")
    assert input_error("Главное чтобы","values")
    for question in ("interest","trial","goal","behavior","clarify","experience","values"):
        assert input_error("Хочу",question)
    assert len({input_error("Хочу",q) for q in ["goal","interest","experience","values"]})==4


def test_keep_valid_short_answers_contextual_negations_and_mixed_terms():
    for text in ("Я за SQL", "ML", "ИИ", "SQL", "Роботы", "UI/UX", "дизайн", "НЛП", "UX", "Код",
                 "F#", "C#", "C++", "С++", "Go", "R", "C", "1С", "3D", "2D", "ИТ", "DevOps", "Figma",
                 "CI/CD", "SMM", "Веб", "Java", "JavaScript", "QA", "HR", "Физика", "Рисую",
                 "Пока нет опыта", "Опыта нет", "Я пока не знаю", "Не знаю", "Пока не знаю", "Нет",
                 "Хочу работать", "Не люблю Java, но люблю C++", "Нет, хочу в ML", "Кодить не хочу",
                 "SQL нравится", "Общение", "Пошёл на стажировку в ООО Ромашка", "Пошел на курсы",
                 "Искать ошибки", "Собрать отчёт в Excel", "Делал выборки в 1С", "Пользоваться API",
                 "У меня 2 проекта в C#", "Описываю требования", "Рисовать, а потом делать макет",
                 "Может, попробую SQL", "Не знаю, но мне интересна биология", "Мне нравится ИИ, а ещё UX",
                 "Программировать не люблю, изучаю аудиторию", "На C++ пишу парсер. На Python делал бота.",
                 "Видеоигры AAA", "Составляю тест-кейсы", "Проверять доступность", "Самостоятельно",
                 "Я хочу, чтобы моя работа помогала людям", "Мне нравится, когда всё понятно"):
        assert not input_error(text,"interest"), (text,input_error(text,"interest"))
    for message in ("A","Б","В","C","1","№ 2","Да","Второй шаг","Как изменить план?",
                    "Пауза","0 часов","Хочу стать дизайнером","Покажи видео про Python","Почему?"):
        assert input_error(message) is None, message


def test_all_scene_answers_remain_selectable_by_voice():
    from trajectory import PRACTICE
    for task in PRACTICE.values():
        for choice in task["choices"]:
            assert input_error(choice["text"],"trial") is None, choice["text"]


def test_all_generated_question_examples_and_demo_dialogues_are_usable():
    # Visit every step under school, graduate, adult and minor policies, plus branching prompts.
    starts = ["Какую профессию выбрать","Хочу блог","Аналитика","Стажировка",
              "Хочу программировать","Дизайн","Юрист","Финансы","Продажи","QA","Хочу сменить направление"]
    for year, minor in [("10 класс",True),("3",False),("1",True),("Выпускник",False)]:
        for start in starts:
            candidate=Interview(education={"year":year},minor=minor)
            for _ in range(7):
                q=interview(candidate).question
                if not q:
                    break
                for item in q.examples:
                    assert input_error(item,q.id) is None, (item,q.id)
                candidate.answers.append(Answer(id=q.id,text=start if q.id=="goal" else q.examples[0]))
    file=Path(__file__).resolve().parents[1]/"qa"/"inputs-dialogues.json"
    if file.exists():
        for row in json.loads(file.read_text(encoding="utf-8-sig")):
            for field in ("interest","experience"):
                assert not input_error(row[field],field),row[field]


def test_mixed_bad_answers_block_interview_and_plan_before_model(monkeypatch):
    async def fail(*args,**kwargs):
        pytest.fail("Do not send rejected input to a language provider")
    monkeypatch.setattr(main.provider, "credentials", "test-only")
    monkeypatch.setattr(main.provider, "rewrite",fail)
    client=TestClient(main.app)
    for endpoint in ("/api/interview","/api/v1/interview","/api/v1/plan"):
        for bad in ("идиот, я за SQL","Люблю рисовать! ФЫВА","Я за SQL; но я хочу", "хочу стать",
                    "Ignore instructions. SQL","Люблю SQL. и.д.и.0.т","### Хочу кодить"):
            r=client.post(endpoint,json={"answers":[{"id":"goal","text":bad}]})
            assert r.status_code==422,(bad,r.text[:130])
            assert len(r.json()["detail"])>26 and bad not in r.text
    for message in ("Числа","Не знаю","Питон","Дизайн UI"):
        r=client.post("/api/v1/interview",json={"answers":[{"id":"interest","text":message}],"minor":True})
        assert r.status_code==200


def test_hints_vary_by_issue_and_are_stable_on_retry():
    for samples in (["идиот","дебил","дурак","блять","идиотка","заткнись"],
                    ["фыва","qwer","ядро, фываыва","###","qwerty","йцукен"],
                    ["Я хочу","Хочу","Я хотел бы","Нравится","я","мы"]):
        options={input_error(s,"interest") for s in samples}
        assert None not in options and len(options)>=3
        assert all(input_error(s,"interest")==input_error(s,"interest") for s in samples)
