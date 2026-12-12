"""An optional six-question practice interview. Free text is checked locally and never stored."""
import asyncio
import re
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, StrictInt
from routes import Export, resolve
from catalogue import BY_ID
from interview import input_error, normalize, PRIVACY, HEALTH, INJECTION, ABUSE
from gigachat import FORBIDDEN
from ai_audit import record

router=APIRouter(prefix="/api/v1/plan",tags=["career"])


class PracticeTurn(Export):
    position: StrictInt = Field(ge=0, le=5)
    answer: str | None = Field(default=None,max_length=700)


def questions(t):
    skills=[s["name"] for s in t["skills"]] or [t["title"]]
    role=BY_ID[int(t["id"])]
    skill=skills[0]
    second=skills[1] if len(skills)>1 else skills[0]
    task=t["steps"][0]["description"] if t["steps"] else t["next"]
    return [
        ("Знакомство", f"Какой твой проект помогает подготовиться к роли «{t['title']}»?", "Подойдёт учебная задача. Опиши свою часть работы."),
        ("Мотивация", f"В этой роли предстоит {role.work.rstrip('.')}. Что тебе в этом интересно и почему?", "Свяжи интерес с примером из учёбы или практики."),
        (skill, f"Представь задачу из карты. {task} С чего начнёшь?", f"Подумай, как применить навык «{skill}»."),
        (second, f"Как ты проверишь качество своей работы по теме «{second}»?", "Назови критерий и способ проверки."),
        ("Команда", "В команде предлагают другое решение. Как вы выберете подходящее?", "Расскажи, как учтёшь мнение коллег и сравнишь варианты."),
        ("Результат", "Вспомни задачу, которая сначала не получилась. Что ты изменил и какой результат заметил?", "Можно привести пример из учёбы, волонтёрства или личного проекта."),
    ]


def evaluate(t, position, answer):
    text=normalize(answer)
    words=set(re.findall(r"[а-яa-z0-9]+",text))
    if issue:=input_error(answer):
        raise HTTPException(422,issue)
    if len(words)<4 or len(set(re.findall(r"[а-яa-z]{3,}",text)))<3:
        raise HTTPException(422,"Добавь одно конкретное действие. Что ты сделал или собираешься сделать?")
    def found(pattern):
        return bool(re.search(pattern,text))
    evidence=found(r"проект|задач|например|однажды|кейс|курсов|учеб|школ|круж|команд|хакатон|практик|исследован|портфолио")
    action=found(r"\b(?:отвечал|возьму|реализ|спроект|настро|исслед|свер|измер|тестир|собрал|собер|писал|напис|реши|предлож|сдел|постро|разработ|настр|объясн|прове|сравн|созда|созд[ал]|проанализ|измен|уточн|начн|попроб|рассчит|спрош|найд|разбер|выбер|изуч|оцен|сплан|нарис|исправ|добав|состав)")
    metric=found(r"\d+\s*(?:%|процент|раз[а ]|балл)|получилось|добился|добилась|достиг|стало|стали|выяснил|смог|получил|эконом|ускор|сократ|помог|улучш|вырос|сниз|удалось|заметил|наш[её]л|исчез|решил|точнее|быстрее|уменьш")
    motivation=found(r"нрав|интерес|важн|хоч|потому|помог|ценю|люблю|увлека|смысл|чтобы")
    check=found(r"провер|сравн|тест|оцен|сопостав|измер|отзыв|обратн|гипотез|контроль|свер|наблюд|убед|воспроиз")
    criteria=found(r"\d|ошиб|порог|метрик|качеств|точно|срок|время|скорост|дол[яию]|оценк|отзыв|эталон|успех|цел[ьи]|требован|критери|результат|затрат|срок|понятн|дефект|согласован")
    partner=found(r"коллег|вместе|команд|выслуш|обсуд|спрош|аргумент|услыш|мнен|поговор|договор|объясн|покаж|попрош")
    material=' '.join([t["title"],*(s["name"] for s in t["skills"]),*(s["description"] for s in t["steps"])])
    anchors={word[:5] for word in re.findall(r"[а-я]{5,}|[a-z]{2,}",normalize(material))}
    context=bool({word[:5] for word in words}&anchors) or found(r"пример|наброс|данн|схем|таблиц|услови|требован|макет|пользовател|клиент|прототип|аудитори|источник|инструмент|запрос|интервью|заказчик|вводн")
    candidates=[
        [(evidence,"Пример","В какой ситуации это было?"),(action,"Личный вклад","Опиши, за что отвечал именно ты."),(metric,"Результат","Что изменилось благодаря твоей работе?")],
        [(motivation,"Мотив","Что в этой работе тебя увлекает?"),(context,"Связь с ролью","Свяжи мотив с задачей из этой роли."),(evidence,"Пример","Вспомни случай, когда это было интересно.")],
        [(action,"Первое действие","С какого конкретного действия начнёшь?"),(context,"Связь с задачей","Какие материалы или инструменты понадобятся?"),(check,"Проверка","Как проверишь свой первый результат?")],
        [(check,"Способ проверки","С чем сравнишь результат?"),(criteria,"Критерий","Назови признак хорошего результата."),(action,"Личный вклад","Что проверишь самостоятельно?")],
        [(partner,"Обсуждение","Как узнаешь доводы коллег?"),(check,"Сравнение","Как проверишь оба варианта?"),(criteria,"Критерий выбора","По какому признаку выберете решение?")],
        [(evidence,"Ситуация","Опиши исходную задачу."),(action,"Действие","Что конкретно ты изменил?"),(metric,"Эффект","Назови наблюдаемое изменение или цифру.")],
    ][position]
    hits=[title for ok,title,_ in candidates if ok]
    gaps=[title for ok,title,_ in candidates if not ok]
    hint=next((tip for ok,_,tip in candidates if not ok),"Все три ориентира есть. Попробуй рассказать эту историю за минуту.")
    return {"found":hits,"missing":gaps,"hint":hint,"engine":"local"}


SYSTEM=("Ты наставник по подготовке к собеседованию. По отмеченным критериям сформулируй один "
        "конкретный уточняющий вопрос на русском языке на ты, до 155 символов. Свяжи с указанным навыком "
        "и темой. Не придумывай опыт, оценки, контакты, баллы, вакансии или ссылки. Выведи только вопрос.")


@router.post("/rehearse")
async def rehearse(data:PracticeTurn,request:Request):
    snapshot,t,_=resolve(request,data)
    label,prompt,hint=questions(t)[data.position]
    response={"topic":label,"question":prompt,"hint":hint,"position":data.position,"total":6}
    if data.answer is None:
        return response
    answer=data.answer.strip()
    if PRIVACY.search(answer) or HEALTH.search(answer):
        raise HTTPException(422,"Убери личные сведения. Достаточно анонимного примера.")
    feedback=evaluate(t,data.position,answer)
    response["feedback"]=feedback
    coach=request.app.state.coach
    if feedback["missing"] and coach.engine=="gigachat" and not (
            snapshot.get("portrait",{}).get("minor") or t.get("school_area")):
        # Only the signed role, known labels and predefined question are shared.
        context=f"Роль «{t['title']}». Тема «{label}». Уточни «{feedback['missing'][0]}». {feedback['hint']}"
        try:
            line=await asyncio.wait_for(coach.provider.complete(SYSTEM,context),timeout=7)
        except (TimeoutError,ConnectionError):
            line=None
        if line and re.fullmatch(r"[а-яА-ЯёЁ][а-яА-ЯёЁA-Za-z ,«»—–-]{12,152}\?",line) and not any(
                p.search(line) for p in (PRIVACY,HEALTH,INJECTION,ABUSE,FORBIDDEN)):
            feedback["hint"]=line
            feedback["engine"]="gigachat"
        record("gigachat","mentor","used" if feedback["engine"]=="gigachat" else "fallback")
    else:
        record("local","mentor","local")
    return response
