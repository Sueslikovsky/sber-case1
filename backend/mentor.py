"""Follow-up dialogue. All actions refer to a verified plan, no LLM output becomes a URL."""
import math
import re
import hashlib
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, StrictInt

import events
import opportunities
import trajectory
import calibration
from catalogue import BY_ID
from coach import priority
from interview import Answer, Interview, PRIVACY, Strict, normalize, rank, HEALTH, input_error
from routes import Export, resolve, signed, build_snapshot, upcoming

router = APIRouter(prefix="/api/v1", tags=["mentor"])
FORMATS = {"people":"Польза для людей", "solo":"Самостоятельная работа", "mentor":"Обратная связь наставника",
           "practice":"Практика и портфолио", "time":"Совмещение с учёбой"}
FACULTY = {
    "data":"Анализ данных и прикладная математика", "people":"Управление и коммуникации",
    "service":"Сервис и работа с клиентами", "finance":"Экономика и финансы", "law":"Юриспруденция",
    "design":"Дизайн и визуальные коммуникации", "content":"Медиа и маркетинг",
    "security":"Информационная безопасность", "robot":"Робототехника и автоматизация",
    "dev":"Программная инженерия", "qa":"Тестирование программ", "systems":"Системный анализ",
}


def portrait(req):
    # A small set of explicit, correctable signals. Do not copy answers into a portable plan.
    known = {a.id: normalize(a.text) for a in req.answers}
    signals = []
    for key, pattern, title in [
        ("behavior", "объясн|отчет|пример|график|помог", "Объяснять идеи другим"),
        ("interest", "исслед|опрос|спрос|интервью", "Изучать запросы людей"),
        ("interest", "цифр|график|таблиц|данн", "Искать связи в данных"),
        ("interest", "рисов|дизайн|эскиз|прототип", "Создавать визуальные решения"),
        ("experience", "команд", "Опыт совместного проекта"),
    ]:
        if re.search(pattern, known.get(key,"")) and not re.search(r"\bне\b|нет опыта",known.get(key,"")):
            signals.append(title)
    if "values" in known and priority(req)!="practice":
        signals.append(FORMATS[priority(req)])
    grade = re.fullmatch(r"(?:[5-9]|10|11) класс",req.education.year)
    return {**calibration.make_profile(req),"signals": signals, "grade": grade.group() if grade else None,
            "tests":{k:int(v) if v.is_integer() else v for k,v in req.tests.model_dump(exclude_none=True).items()} if req.tests else {}}


class Turn(Strict):
    role: Literal["assistant","user"]
    text: str = Field(max_length=1800)


class Ask(Export):
    message: str = Field(min_length=1,max_length=700)
    history: list[Turn] = Field(default_factory=list,max_length=12)


class Interpret(Export):
    position: StrictInt = Field(ge=0,le=2)
    message: str = Field(max_length=700)


_LABELS = (
    r"1|один|перв(?:ый|ая|ое|ую)|а|a",
    r"2|два|втор(?:ой|ая|ое|ую)|б|b",
    r"3|три|трет(?:ий|ья|ье|ью)|в|c",
)


def _scene_choice(message, options):
    """Compare only displayed strings, without access to scores or feedback."""
    def plain(text):
        return " ".join(re.findall(r"[а-яa-z0-9]+",normalize(text)))
    phrase=plain(message)
    for i,label in enumerate(_LABELS[:len(options)]):
        if re.fullmatch(r"(?:(?:я|бы|выберу|выбираю|выбрала?|мой|ответ|вариант|под|номером|номер) )*"
                        rf"(?:{label})(?: й)?(?: вариант| ответ)?",phrase):
            return i,"В ответе есть номер или буква варианта."
    for i,option in enumerate(options):
        if phrase==plain(option):
            return i,"Фраза совпала с текстом варианта."
    if re.search(r"\b(?:не|или|либо|кроме)\b",phrase):
        return None,"Уточни один вариант, например «второй»."
    def terms(text):
        return {word[:5] for word in trajectory._keywords(text) if len(word)>=4}
    query=terms(phrase)
    scores=sorted(((len(query & terms(text)),i) for i,text in enumerate(options)),reverse=True)
    best,index=scores[0]
    # A single shared word or a tie cannot discriminate between answers.
    if best>scores[1][0] and (best>=2 or (len(query)==1 and len(next(iter(query)))>=5)):
        return index,"По ключевым словам этот вариант ближе всего. Проверь выбор."
    return None,"Не удалось выбрать один ответ. Назови его номер или нажми на вариант."


@router.post("/plan/interpret")
def interpret(data:Interpret, request:Request):
    _,track,_=resolve(request,data)
    if data.position>=len(track["scene"]):
        raise HTTPException(422,"Проверь номер ситуации.")
    message=data.message.strip()
    if PRIVACY.search(message) or HEALTH.search(message):
        return {"choice":None,"reason":"Назови один вариант без личных сведений или выбери его на экране."}
    # A, Б and В are valid scene labels, even though A and В alone are
    # unfinished phrases in an ordinary interview.
    if issue:=input_error(message,"trial"):
        if not re.fullmatch(r"(?:(?:я|бы|выберу|выбираю|выбрала?|мой|ответ|вариант|под|номером|номер)\s+)*[абвabc][.!?]?",normalize(message)):
            return {"choice":None,"reason":issue}
    options=[c["text"] for c in track["scene"][data.position]["choices"]]
    choice,reason=_scene_choice(message,options)
    return {"choice":choice,"reason":reason}


def reply(t, text, items=(), proposal=None, *, engine="local",fallback=False):
    if len(text)>520:
        text=text[:518].rsplit(" ",1)[0].rstrip(".,—")+"…"
    return {"track_id":t["id"], "answer":text, "items":list(items)[:3], "proposal":proposal,
            "engine":engine,"fallback":fallback}


def change(snapshot, track, label):
    snapshot["version"]=snapshot.get("version",1)+1
    return {"label":label,"track_id":track["id"],"plan":signed(snapshot)}


def pace(t, done, hours, *, restart=True):
    """Time boxes for practice, never presented as a course's actual length."""
    t["hours"]=hours
    if restart or not t.get("practiceStart"):
        t["practiceStart"]=events.today().isoformat()
    start=date.fromisoformat(t["practiceStart"])
    for idx, step in enumerate(s for s in t["steps"] if s["id"] not in done):
        step["week"]=1+idx//hours
        step["due"]=(start+timedelta(days=7*step["week"]-1)).isoformat()
    for step in t["steps"]:
        if step["id"] in done:
            step.pop("week",None)
            step.pop("due",None)
    t["advice"]=f"До {hours} ч в неделю. На практику по каждому шагу отведём один час. Длительность материалов в каталоге не указана."


def target(message, tracks, default):
    if "шаг" in message and not re.search("рол|вариант|трек",message):
        return default
    for idx,rule in enumerate([r"\bперв\w* (?:рол|вариант|професси|направлен|трек)|\b1[уюяй]\b|(?:роль|вариант|трек) 1\b",
                               r"\bвтор\w* (?:рол|вариант|професси|направлен|трек)|\b2[уюяй]\b|(?:роль|вариант|трек) 2\b"]):
        if idx<len(tracks) and re.search(rule,message):
            return tracks[idx]
    for track in tracks:
        if normalize(track["title"]) in message:
            return track
    return default


def references(t):
    return [s["name"] for s in t["skills"] if s["status"] in ("Есть пример","Решено на практике")]


def explain(t, portrait):
    support=references(t)
    check=[s["name"] for s in t["skills"] if s["name"] not in support]
    reasons=[]
    if support:
        reasons.append("В качестве опоры есть примеры по навыкам «"+"», «".join(support)+"».")
    if signals:=portrait.get("signals"):
        reasons.append("Твои ориентиры — "+", ".join(signals[:2]).lower()+".")
    if check:
        reasons.append("Ещё стоит проверить «"+check[0]+"».")
    return " ".join([t["title"]+".",t["why"],*reasons])


def role_overview(t, remaining):
    """Stay on the selected map, including its school-specific introduction."""
    skills=", ".join(s["name"] for s in t["skills"])
    role=BY_ID[int(t["id"])]
    intro=f"{t['title']}. Здесь важно {role.work}. Навыки для практики — {skills}."
    items=remaining or t.get("continuation") or t["steps"]
    if not items:
        intro+=" Материалов пока нет. Попробуй примерку роли."
    elif t.get("school_area"):
        intro+=" Проверь себя на школьном проекте."
    return reply(t,intro,items[:2])


_ROLE_CONTEXT=re.compile(r"\b(?:професси\w*|специальност\w*|направлени\w*|рол[ьиеяю]|трек\w*|"
                         r"мо(?:я|й|ю|ей|ем|его)|эт(?:ой|ом|у|ого|от|а|о)|выбранн\w*|(?:перв|втор)(?:ой|ому|ом|ую))\b")


def material_search(text, t, kind=None):
    clean=re.sub(r"\b(?:найди|покажи|хочу|подбери|только|про|мне|еще|курс\w*|материал\w*|стать\w*|видео|аудио|по|для|пожалуйста|нужен|есть|ли)\b"," ",_ROLE_CONTEXT.sub(" ",text))
    keywords=re.findall(r"[\w+#]{2,}",clean)
    query=" ".join(keywords)
    if not trajectory._keywords(query) and _ROLE_CONTEXT.search(text):
        return [s for s in (*t["steps"],*t.get("continuation",[])) if not kind or s["kind"]==kind][:3]
    published=opportunities.search_materials(query,track=t,kind=kind)
    results=trajectory.search_catalog(query,kind=kind,limit=3) if keywords else [
        s for s in t["steps"] if not kind or s["kind"]==kind]
    return (published+results)[:3]


# These are public, finite labels. Neither the user's wording nor a client-supplied
# assistant turn is trusted as context for a provider.
_QUESTIONS={
    "apply":("Как получить приглашение на собеседование?",r"попасть на (?:собесед|интервью)|приглас|позвал|позовут|получить оффер|привлечь вниман|добиться интервью|позвать"),
    "cover":("Что написать в отклике на вакансию?",r"сопроводител|в отклике|написать (?:в |для )?(?:hr|рекрутер|работодател)|откликнут|письмо|сообщение рекрутер"),
    "resume":("Как оформить резюме для этой роли?",r"резюме|\bcv\b"),
    "portfolio":("Какие работы показать в портфолио?",r"портфолио|какой (?:проект|кейс)|показать (?:работ|проект)|оформить кейс"),
    "interview":("Как подготовиться к собеседованию на эту роль?",r"собеседован|интервью|самопрезентац|спросят|рассказать о себе"),
    "silence":("Что делать, если мне отказали или не ответили?",r"не ответ|не отвечают|отказ(?:ал|ы|ов)|игнорируют|не берут"),
    "tools":("С какими инструментами стоит начать работу?",r"инструмент|какие программы|какой софт|что установить|какой стек"),
    "review":("Как проверить качество своей работы?",r"проверить (?:качество|себя|работу|результат)|оценить (?:проект|работу|себя)|как (?:понять|узнать),? что (?:я )?готов"),
    "start":("Как найти первую работу или стажировку?",r"трудоустро|устроиться|искать работу|найти (?:первую )?(?:работу|стажиров)|первую работу|начать карьер|стартовать|поиск работы|попасть (?:на стажиров|в компани|в команд)|получить (?:стажиров|работу)|(?:как|чтобы) (?:мне )?стать\b"),
    "remote":("Как найти удалённую работу и показать готовность к ней?",r"удален[нк]|дистанционн|из дома|гибридн|совмещать с учебой"),
    "novice":("Как получить первый опыт?",r"опыта нет|без опыта|нет (?:никакого )?опыта|опыт[а]? работы|нет работ|нович|с нуля|никогда не|ничего не умею"),
    "worry":("Как справиться с сомнением в своих силах?",r"боюсь|страшно|страх|сомнева|не уверен|волнуюсь|не получится"),
    "support":("Где получить обратную связь?",r"наставник|обратн\w* связ|кто (?:помож|провер)|фидбек|ментор"),
    "salary":("Как узнать зарплату по профессии?",r"зарплат|сколько платят|зарабат|доход|оклад|деньг"),
    "future":("Как развиваться в профессии дальше?",r"перспектив|\bрост\b|выраст|развиваться|карьерн\w* пут|заменит ли|востребован"),
    "role":("Что важно в этой профессии?",r"важн|професси|задач|обязанност|требован|навык|понадоб|чем занима"),
    "example":("Покажи практический пример по этой роли.",r"\bпример\b|например|как именно|подробнее|поясни|поподробнее|как это|покажи как"),
    "practice":("Как отработать этот навык на практике?",r"практик|тренир|освоить|научиться|попробовать|что изучать|улучшить"),
    "clarify":("Предложи конкретную пробу роли и уточни, какую часть разобрать.",r"(?!)"),
}
_FOLLOWUP=re.compile(r"^(?:а |ну |и )?(?:да|давай|дальше|еще|продолжи|подробнее|как именно|какие именно|например|пример|скажи как|что потом|почему|и что|если|как это|покажи|какую|что написать|с чего начать)\b")


def _topic(text):
    if re.search(r"собеседован|интервью",text) and re.search(r"приглас|позвал|позовут|добиться|получить приглаш|попасть",text):
        return "apply"
    if re.search(r"\b(?:не ответ|не берут|не позвали|получил[аи]? отказ)",text):
        return "silence"
    return next((key for key,(_,pattern) in _QUESTIONS.items() if re.search(pattern,text)),None)


def _dialogue(text,history):
    # Keep only adjacent user turns from the same topic. A catalogue command
    # or explicit change of goal should end the previous conversation.
    recent=[]
    for turn in reversed(history):
        if turn.role!="user":
            continue
        prior=normalize(turn.text)
        if (PRIVACY.search(prior) or HEALTH.search(prior) or input_error(prior) or
                re.search(r"сменить|перейти|часа? в неделю|пауза|только стажировки|найди материал",prior)):
            break
        if topic:=_topic(prior):
            recent.append(topic)
        if len(recent)>=3:
            break
    recent.reverse()
    topic=_topic(text)
    carry=next((x for x in reversed(recent) if x not in ("example","novice","worry")),None)
    if topic=="cover" and re.search("напиш|написа|состав|пример|шаблон",text):
        return "cover",recent,"example"
    if topic in ("apply","start","resume","portfolio","interview") and re.search(
            r"\b(?:пример|шаблон|задай вопрос|отрепетир\w*|потренир\w*)\b",text):
        return topic,recent,"example"
    if carry and (topic in ("example","novice","worry") or not topic and _FOLLOWUP.search(text)):
        return carry,recent,topic or "example"
    return topic,recent,None


def _skill_question(t,text,history):
    """Resolve the current skill against the signed track, never arbitrary user text."""
    def match(value):
        for skill in t["skills"]:
            key=trajectory._SKILL_IDS.get(skill["name"])
            if key and (normalize(skill["name"]) in value or trajectory._mentions(value,trajectory.PRACTICE[key])):
                return skill["name"]
    named=match(text)
    if named:
        return named
    if re.search(r"^(?:а |ну )?(?:как (?:это|именно|научиться)|зачем|почему|подробнее|приведи пример|давай|например|покажи пример|да\b)",text):
        previous=next((turn.text for turn in reversed(history) if turn.role=="user"),"")
        if previous and not (PRIVACY.search(previous) or HEALTH.search(previous)):
            return match(normalize(previous))
    return None


def _skill_example(t,skill):
    job=next((s for s in t["steps"] if s["skill"]==skill),None)
    task=job["description"] if job else trajectory.PRACTICE[trajectory._SKILL_IDS[skill]]["assignment"]
    concept={
        "Прототипирование":"Прототип показывает, что произойдёт при действии пользователя. В Figma можно связать несколько экранов и проверить переходы.",
        "Композиция":"Композиция управляет порядком чтения. Размер, контраст и отступы помогают выделить главное сообщение.",
        "Обратная связь":"Уточни, где человек остановился и чего ожидал. Это помогает отличить личный вкус от проблемы в работе.",
        "SQL":"SQL — язык запросов к таблицам. С его помощью можно, например, посчитать число регистраций по дням.",
        "Excel":"В Excel можно собрать сводную таблицу и проверить, как меняется показатель по группам.",
        "Визуализация данных":"График помогает заметить тренд или выброс. Для сравнения во времени подойдёт линия с подписями осей.",
        "Python":"Python позволяет автоматизировать повторяющиеся действия. Для старта можно обработать небольшой файл с учебными данными.",
        "Git":"Git хранит историю изменений. По ней можно объяснить, что поменялось и зачем.",
    }.get(skill,f"В роли «{t['title']}» навык «{skill}» помогает {BY_ID[int(t['id'])].work}.")
    return concept+" "+task,([job] if job else [])


def _advice(t,topic,follow,remaining):
    """Local answers rely on the same task and verified links as the map."""
    role=BY_ID[int(t["id"])]
    example=t["next"]
    skill=(remaining or t["steps"] or [{}])[0].get("skill",t["skills"][0]["name"])
    first=f"Для роли «{role.title}»"
    # The partner catalogue distinguishes candidate-facing and recruiter-facing advice.
    cards={"apply":(579,530),"interview":(579,),"resume":(530,),"cover":(530,),
           "novice":(530,),"start":(530,579),"support":(531,190),"silence":(530,)}
    resources=[r for row in cards.get(topic,()) if (r:=trajectory.catalog_item(f"dev-{row}"))]
    if follow=="novice":
        answer=f"Подойдёт учебная работа. {example} В резюме укажи, что это учебный проект, и приложи результат. На встрече объясни, что получилось и что осталось проверить."
    elif follow=="worry":
        answer=f"Начни с репетиции с другом. Пусть он спросит, как ты проверяешь навык «{skill}». Покажи один пример, объясни выбор и назови трудность. Хочешь пробный вопрос?"
    elif follow and topic=="silence":
        answer=f"«Здравствуйте! Пишу по поводу отклика на позицию „{role.title}“. Подскажите, пожалуйста, есть ли решение по моей кандидатуре? Если отбор уже завершён, буду рад получить рекомендацию по моей работе»."
    elif follow and topic in ("apply","start","cover"):
        answer=(f"Шаблон отклика на позицию «{role.title}»\n«Здравствуйте! Меня заинтересовала задача — {role.work}. "
                "В учебном проекте я [свой вклад]. Вот [ссылка на работу]. Можно обсудить мой подход на короткой встрече?» Замени скобки реальными фактами.")
    elif follow and topic=="portfolio":
        answer=f"Пример структуры кейса для роли «{role.title}»\nСначала покажи задачу. {example} Добавь исходную версию, замечание от зрителя и правку. Заверши одним выводом о результате."
    elif follow and topic=="resume":
        answer=f"Пример строки для резюме\n«Учебный проект по теме „{skill}“. Задача — [что требовалось]. Моя часть — [действие]. Результат — [что можно показать или проверить]». Убери всё, чего ещё не делал."
    elif follow and topic=="interview":
        answer=(f"Вопрос для репетиции по теме «{skill}»\n«Какую задачу ты решал и как проверил результат?» "
                f"Если примера ещё нет, вот упражнение. {example} Расскажи, что изменилось после проверки.")
    elif topic=="tools":
        tools={"18":"Бумага для эскиза и Figma для макета. Сравни два варианта шрифта и отступов.",
               "16":"Начни с Figma. Свяжи два экрана в прототип и дай знакомому выполнить задачу без подсказки.",
               "3":"Начни с таблицы и SQL для подсчётов. Для графика подойдёт Excel или Python.",
               "14":"Начни с Python, редактора кода и Git для истории правок."}
        answer=f"{role.title}. "+tools.get(t["id"],f"Ориентируйся на задачу «{skill}». Начни с доступного инструмента для учебного примера.")+" "+example
        resources=remaining[:1]
    elif topic=="review":
        answer=f"Проверим работу по теме «{skill}». {example} Запиши критерий успеха до начала проверки. Попроси другого человека повторить действие без подсказок и сравни результат с критерием."
    else:
        answers={
            "apply":f"{first} подготовь пример под конкретную вакансию. {example} Добавь ссылку в резюме и попроси о встрече. Нужен пример отклика?",
            "cover":f"Начни с позиции «{role.title}». Укажи, какая задача тебе интересна, что ты уже пробовал и где посмотреть результат. Заверши вопросом о встрече. Показать шаблон письма?",
            "resume":f"В заголовке укажи «{role.title}». Затем опиши один проект по схеме «задача → мой вклад → результат». Покажи, как применялся навык «{skill}». Если опыта пока нет, добавь учебный проект. {example}",
            "portfolio":f"{first} покажи путь от задачи до решения. {example} Положи рядом исходный вариант, правку после отзыва и итог. Подпиши, какая часть работы была твоей.",
            "interview":f"{first} подготовь короткий рассказ о проекте. {example} Объясни цель, свой выбор и способ проверки результата. В конце спроси, что ждут от новичка в первый месяц. Дать пробный вопрос?",
            "silence":"Проверь, что ссылка на работу открывается без запроса доступа. Если срок ответа прошёл, один раз уточни статус. При отказе попроси назвать один навык для доработки. Хочешь пример сообщения?",
            "start":f"Поищи стажировки и начальные позиции по запросу «{role.title}». Выдели в описаниях повторяющиеся задачи. Подготовь учебный пример. {example} Покажи его вместе с резюме и коротким откликом.",
            "remote":f"Ищи позиции «{role.title}» с подходящим форматом и уточняй график встреч у команды. Покажи, что можешь объяснить решение письменно. {example} Приложи короткую записку о том, что изменилось после проверки.",
            "novice":f"Для начала подойдёт учебный проект по теме «{skill}». {example} Попроси знакомого проверить результат. Сохрани правку и коротко объясни, что изменилось.",
            "worry":f"Проверим одну небольшую задачу без оценки. {example} Цель — заметить, что получается и где нужна помощь. Что вызывает больше сомнений, навык «{skill}» или разговор с работодателем?",
            "support":f"Попроси наставника или одногруппника проверить конкретный результат. {example} Спроси, что было понятно сразу и где возник вопрос. Поправь один момент и повтори проверку.",
            "salary":f"В карте нет проверенных данных о зарплате. Для позиции «{role.title}» сравни предложения с одинаковым уровнем опыта, городом и графиком. Уточни у рекрутера, что входит в фиксированную часть.",
            "future":f"{first} начни с самостоятельной задачи. {example} Затем усложни условия и объясни решение другому человеку. Сравни свой пример с требованиями следующего уровня.",
        }
        answer=answers.get(topic)
        if not answer:
            task=remaining[0]["description"] if remaining else example
            answer=(f"{first} предлагаю проверить навык «{skill}». {task} "
                    "Хочешь разобрать задание на примере или подготовиться к отклику?")
            if topic!="clarify":
                resources=remaining[:1]
    return answer,resources


async def _discuss(coach,t,topic,recent,follow,remaining,*,private=False,local=None,skill=None):
    answer,items=local or _advice(t,topic,follow,remaining)
    if private or topic=="salary" or BY_ID[int(t["id"])].group=="security":
        return reply(t,answer,items)
    role=BY_ID[int(t["id"])]
    question=_QUESTIONS[topic][0]
    if follow:
        question+=" Уточнение. "+_QUESTIONS[follow][0]
    if skill:
        question=f"Объясни навык «{skill}» на примере работы. "+question
    context={"роль":role.title,"обязанности":role.work,"задача":role.step,
             "вопрос":question,"предыдущие темы":[_QUESTIONS[k][0] for k in recent],
             "навыки":[s["name"] for s in t["skills"]],
             "ближайшая практика":[s["skill"] for s in remaining[:1]],
             "материалы":[card["title"] for item in items if (card:=trajectory.catalog_item(item["id"]))]}
    generated=await coach.discuss(context)
    if generated:
        if role.title.casefold() not in generated.casefold():
            generated=role.title+". "+generated
        return reply(t,generated,items,engine=coach.engine)
    return reply(t,answer,items,fallback=coach.engine!="local")


def _empty_search(track, category, history):
    """Ask at most twice, then leave the user an actionable path outside empty search."""
    prompts={
        "стажировки":("В каком городе искать стажировку?","Для стажировки укажи одно направление или навык."),
        "вакансии":("В каком городе искать вакансию?","Для вакансии укажи одно направление или навык."),
        "материалы":("Какую тему поискать в материалах?","Какой формат нужен — видео, статья или аудио?"),
    }
    questions=prompts[category]
    attempt=0
    for msg in reversed(history):
        if msg.role!="assistant":
            continue
        if not any(msg.text.endswith(q) for q in questions):
            break
        attempt+=1
    if attempt>=2:
        return {**reply(track,"В каталоге пока нет совпадений. Можно создать подписку в меню «Ещё»." if category!="материалы"
                      else "Такого материала в каталоге пока нет. Попробуй практику по карте."),
                "status":"insufficient_catalog"}
    return {**reply(track,"Не нашёл совпадения. "+questions[attempt]),"status":"clarify_catalog"}


@router.post("/plan/ask")
async def ask(data:Ask, request:Request):
    snapshot,current,_=resolve(request,data)
    tracks=snapshot["tracks"]
    text=normalize(data.message)
    t=target(text,tracks,current)
    done=data.done if current["id"]==t["id"] else []
    remaining=[s for s in t["steps"] if s["id"] not in done]
    if PRIVACY.search(text):
        return reply(t,"Убери контактные данные и номера документов. Для обсуждения карты хватит названия навыка или направления.")
    if HEALTH.search(text):
        return reply(t,"Здоровье не определяет твои интересы. Выберем удобный формат и задачи, которые хочешь попробовать?")
    if issue:=input_error(text):
        return reply(t,issue)
    if re.match(r"^(?:(?:хочу|давай|помоги|можно|пожалуйста|начать)\s+)*(?:примерить|примерь|примерка|попробовать|попробуй)\s+(?:(?:первую|вторую|другую|эту|новую)\s+)?рол[ьи]",text):
        if "другую роль" in text:
            t=next((x for x in tracks if x["id"]!=current["id"]),current)
        if not t.get("scene"):
            return reply(t,"Для этого направления пока нет задач. Можно сравнить роли.")
        return {**reply(t,"Попробуем рабочую задачу по направлению «"+t["title"]+"»."),"action":"scene"}
    if re.fullmatch(r"(?:(?:проведи|начни|давай|начать|хочу|пройти|провести|запусти|пробное|тренировочное|со мной|репетиция|пожалуйста)\s+)*(?:собеседование|интервью)[.?!]?",text):
        return {**reply(t,"Пройдём шесть вопросов по направлению «"+t["title"]+"»."),"action":"rehearse"}
    if t.get("school_area"):
        from admission_catalog import school_answer
        previous=data.history[-1].text if data.history and data.history[-1].role=="assistant" else ""
        answer=school_answer(t,snapshot["portrait"]["grade"],text,data.program_id if current==t else None,previous)
        if answer:
            return reply(t,*answer)
    # Short answers to an explicit clarification are scoped to that single search.
    if data.history and data.history[-1].role=="assistant" and data.history[-1].text.startswith("Не нашёл совпадения.") and not re.search(
            r"пауз|сменить|спасибо|направлени|сравни|календар|как |почему|собеседован|час|поступ|подбери|найди|покажи|ваканс|стажир|меропр",text):
        last=data.history[-1].text
        previous=data.history[-3].text if len(data.history)>=3 and data.history[-3].role=="assistant" else ""
        if previous.startswith("Не нашёл совпадения.") and len(data.history)>=2:
            text=normalize(data.history[-2].text)+" "+text
        text=("стажировки " if "стажиров" in last else "вакансии " if "ваканси" in last else "материалы ")+text
    if re.search(r"девуш|женщин|парн|мужчин|национальн|по возраст|для моего пола|мальчик|девочк",text):
        return reply(t,"Пол, возраст и происхождение не определяют пригодность к работе. Сравним задачи и навыки двух ролей? "+t["next"])
    step=re.search(r"(перв|втор|трет)\w*\s+шаг",text)
    if step:
        ix=["перв","втор","трет"].index(step[1])
        if ix>=len(t["steps"]):
            return reply(t,"Такого шага в карте пока нет. Можно выбрать доступный материал или обсудить пробел.")
        s=t["steps"][ix]
        return reply(t,s["description"],[s])
    if re.search(r"\b(?:трет|четверт)|(?:роль|трек|вариант) [3-9]",text) and len(tracks)<3:
        return reply(t,"В этой карте только два направления. Уточни, какое сравнить, или предложи новую цель.")
    duration=re.sub(r"\b(один|два|три|четыре|пять)\b(?=\s+час)",lambda m:str(["","один","два","три","четыре","пять"].index(m[1])),text)
    hours=re.search(r"(?<![\d.,-])(\d{1,3})\s*(?:ч\b|час\w*)",duration)
    if hours:
        value=int(hours[1])
        if not 1<=value<=40:
            return reply(t,"Укажи от 1 до 40 часов в неделю. Если нужна пауза, напиши «Пауза».")
        if not remaining:
            return reply(t,"Заданий для перераспределения пока нет. Можно выбрать другой трек.")
        pace(t, done, value)
        t.pop("paused",None)
        weeks=math.ceil(len(remaining)/value)
        return reply(t, f"Осталось заданий — {len(remaining)}. При {value} ч в неделю понадобится примерно {weeks} нед. Это план практики, по часу на шаг. Выполненное сохранится.",proposal=change(snapshot,t,"Принять новый темп"))
    if re.search(r"просроч|не успева|отстаю|перенес[ти]|сдвин[ьу]|перепланир",text):
        if not remaining:
            return reply(t,"Нет незавершённых шагов для переноса.")
        if t["id"]!=current["id"]:
            return reply(t,"Открой это направление и повтори просьбу, чтобы учесть выполненные в нём шаги.")
        if not t.get("hours"):
            return reply(t,"Сколько часов в неделю получится выделить на практику? Например, «2 часа в неделю».")
        late=sum(s.get("due", "9999-12-31")<events.today().isoformat() for s in remaining) if not t.get("paused") else 0
        pace(t,done,t["hours"])
        t.pop("paused",None)
        return reply(t, (f"Пропущено сроков — {late}. " if late else "")+"Отсчитаем недели от сегодняшнего дня. Завершённые шаги сохранятся.",
                     proposal=change(snapshot,t,"Перенести оставшиеся шаги"))
    if re.search(r"пауз|передышк|приостанов|устал|выгор|возобнов|снять пауз",text):
        was_paused=t.get("paused")
        t["paused"]=not bool(re.search(r"возобнов|снять пауз",text))
        if was_paused and not t["paused"] and t.get("hours"):
            pace(t,done,t["hours"])
        return reply(t,"Сохраню твои результаты. Вернуться можно в любое время." if t["paused"] else "Предлагаю продолжить с ближайшего незавершённого шага.",proposal=change(snapshot,t,"Взять паузу" if t["paused"] else "Возобновить план"))
    if re.search(r"сменить|меняю цель|хочу (?:стать|быть|теперь|в )|перейти (?:в|на)|переквалифиц|поменяй|перепрофил",text) or (
        data.history and "Какое занятие или профессию" in data.history[-1].text
    ):
        portrait_data=snapshot.get("portrait",{})
        req=Interview(answers=[Answer(id="interest",text=text)],finish=True,minor=portrait_data.get("minor",False),
                      tests=portrait_data.get("tests") or None,education={"year":portrait_data.get("grade") or ""})
        ranked,_,_=rank(req)
        if not ranked:
            return reply(t,"Какое занятие или профессию примерим вместо текущего направления?")
        alternative=next((x for x in tracks if x["id"]==str(ranked[0])),None)
        if not alternative:
            plan=await build_snapshot(req,request)
            alternative=plan["tracks"][0]
            snapshot["tracks"]=[current,alternative]
        calibration.revise(portrait_data,current,tracks,text,None)
        calibration.refresh_practice(portrait_data,snapshot["tracks"])
        return reply(t, "Предлагаю перейти на «"+alternative["title"]+"». Сохраним предыдущий трек и выполненные шаги. Подтверди смену цели.",proposal=change(snapshot,alternative,"Сменить направление"))
    private=bool(snapshot.get("portrait",{}).get("minor") or t.get("school_area"))
    coach=request.app.state.coach
    topic,recent,follow=_dialogue(text,data.history)
    if topic in (None,"role","practice","example","support") and not re.search(
            r"найди|подбери|материал|стать[ияюе]|видео|аудио|курс|ваканс|стажир|сравни|первый шаг",text):
        focus=_skill_question(t,text,data.history)
        if focus and re.search(r"как|что|зачем|почему|объясни|пример|осво|подробнее|поясни|давай",text):
            return await _discuss(coach,t,"practice",recent,follow,remaining,private=private,
                                  local=_skill_example(t,focus),skill=focus)
    if (topic and (follow or topic not in ("role","practice","example")) and not re.search(
            r"найди|подбери|только |материал|стать[ияюе]|видео|аудио|курс\b|покажи ваканс|какие ваканс|"
            r"\b(?:кандидат|пользовател)\w*\b.*(?:интервью|собеседован)|(?:интервью|собеседован)\w* с (?:пользовател|кандидат)",text)):
        return await _discuss(coach,t,topic,recent,follow,remaining,private=private)
    if re.search(r"стажир|ваканс|работодател|\bкурс",text):
        kinds={"internship"} if "стажир" in text else {"vacancy"} if "ваканс" in text or "работодател" in text else {"course"}
        openings=[x for x in opportunities.list_open(t) if x["kind"] in kinds]
        subject=re.sub(r"\b(?:найди|хочу|записаться|пройти|предложи|покажи|какие|есть|доступн\w*|"
                       r"открыт\w*|стажир\w*|ваканс\w*|работодател\w*|курс\w*|подбери|мне|подход\w*|"
                       r"пожалуйста|для|этого|трек\w*|направлени\w*|моего|роли|новые|сейчас|где)\b"," ",text)
        terms=trajectory._keywords(subject)
        if terms:
            def relevant(row):
                topics=trajectory._keywords(" ".join([row["title"],row["description"],row.get("city") or "",*row["skills"],*row["roles"]]))
                return (terms & trajectory.TECHNICAL)<=topics and bool(terms & topics)
            openings=[row for row in openings if relevant(row)]
        if openings:
            return reply(t,"Подходящие предложения партнёра. Подать заявку можно в кабинете.",openings[:4])
        if "course" in kinds:
            resources=material_search(text,t)
            return reply(t,"Подходящего курса с записью нет. "+("Для самостоятельной подготовки есть материалы из каталога." if resources else "Попробуй мини-тест по навыкам или уточни тему."),resources)
        return _empty_search(t,"стажировки" if "internship" in kinds else "вакансии",data.history)
    if re.search(r"меропр|календар|хакатон|событи",text):
        ev=t.get("event")
        if not ev or ev!=upcoming(t):
            return reply(t,"В карте нет актуального мероприятия. Обнови подбор, чтобы сверить расписание.")
        return reply(t,ev["label"]+". "+ev["description"],[ev])
    if re.search(r"сравн|отлич|разниц|обе роли",text):
        return reply(t,"\n\n".join(x["title"]+" — "+BY_ID[int(x["id"])].work+"." for x in tracks))
    if re.search("поступ|абитури|вуз|егэ",text):
        return reply(t,school(t))
    overview=re.search(r"\b(?:важн|главн|задач|обязанност|требован|понадоб|пригод|потребу|"
                       r"что (?:мне )?(?:нужно|надо|знать|уметь|дела|учить|изуч)|чем занят|чем занима)",text)
    role_topic=re.search(r"\b(?:рол[ьиеяю]|професси|специальност|направлени|трек)",text)
    if (overview or role_topic and re.search("расскажи|професси|подробнее",text)) and not re.search(
            r"найди|подбери|материал|стать[ияюе]|видео|аудио|почему|подхожу|пробел|чего не хватает|дальше|следующ",text):
        info=role_overview(t,remaining)
        return await _discuss(coach,t,"role",recent,follow,remaining,private=private,
                              local=(info["answer"],info["items"]))
    if re.search(r"почему|объясни|основан|втор|первую роль|первой роли|уверен|подхожу",text) and not re.search("статьи|видео|аудио",text):
        return reply(t,explain(t,snapshot.get("portrait",{})),remaining[:1])
    if re.search("школ|класс",text):
        return reply(t,school(t))
    if "практикум" in text and t.get("lab"):
        lab=t["lab"]
        return reply(t,f"В практикуме верно {lab['score']} из {lab['total']}. "+lab["advice"])
    if re.search("навык|пробел|чего не хватает",text) and not re.search("подбер|найди|обуч|статьи|видео",text):
        skill_text="\n".join(s["name"]+" — "+s["status"].lower()+"." for s in t["skills"])
        return reply(t,t["title"]+".\n"+skill_text+"\nВ разделе «Разбор и мини-тест» можно учесть результат примерки.",remaining[:2])
    kind=next((k for pattern,k in [("видео","Видео"),(r"\bстать(?:я|и|ю|ей|ях)\b","Статья"),("аудио","Аудио")] if re.search(pattern,text)),None)
    if kind or re.search(r"учит|навык|обуч|курс|найди|материал|подбери|покажи|sql|python|excel",text):
        resources=material_search(text,t,kind)
        if not resources:
            if re.search(r"figma|фигм|прототип|композиц",text) and t["id"] in {"16","18"}:
                focus="Прототипирование" if "композиц" not in text else "Композиция"
                step=next((x for x in t["steps"] if x["skill"]==focus),None)
                if step:
                    return reply(t,"Прямого урока в каталоге нет. "+step["description"],
                                 [step] if not kind or step["kind"]==kind else [])
            return _empty_search(t,"материалы",data.history)
        return reply(t,"По запросу нашлись материалы в разделе «Развитие». Это аннотации из каталога.",resources)
    if re.search("дальше|начать|следующ|остал|прогресс|продолж|план|первый шаг",text):
        if not remaining:
            return reply(t,"Все первые шаги выполнены. Попробуй продолжение или покажи результат наставнику." if t["steps"] else "Материала нет. Пройди мини-тест или начни с самостоятельной практики. "+t["next"],t.get("continuation",[]))
        return reply(t,remaining[0]["description"],remaining[:1])
    if re.search("врем|нагрузк|успева|занят|часов",text):
        return reply(t,"Сколько времени оставим на практику? Например, напиши «2 часа в неделю».")
    # A generic utterance is not a request for a global catalogue search.
    # Search an implicit query only for a named tool or a skill of this role.
    if trajectory._keywords(text) & trajectory.TECHNICAL or any(normalize(s["name"]) in text for s in t["skills"]):
        ideas=trajectory.search_catalog(text,limit=2)
        if ideas:
            return reply(t,"По этой теме нашлись материалы в каталоге.",ideas)
    return await _discuss(coach,t,topic or "clarify",recent,follow,remaining,private=private)


def school(t):
    idea=FACULTY.get(BY_ID[int(t["id"])].group,t["title"])
    focus={"3":"графики и доли","24":"русский язык и структуру текста","14":"информатику и алгоритмы",
           "30":"обществознание и аргументацию","33":"физику и математику",
           "18":"рисунок и композицию"}.get(t["id"],t["skills"][0]["name"].lower())
    return f"Попробуй направление «{idea}». Подтяни {focus}. В разделе «Вузы» сравни программы и проверь условия поступления."

class Adjust(Export):
    played: list[StrictInt] = Field(default_factory=list,max_length=3)
    hours: StrictInt | None = Field(default=None,ge=1,le=40)
    soft: list[StrictInt] = Field(default_factory=list,max_length=3)
    correction: str|None = Field(default=None,min_length=1,max_length=700)
    dismiss: Literal["logic","communication","code","product","system"]|None = None
    confirm: Literal["logic","communication","code","product","system"]|None = None


SOFT=[
    ("В проекте разошлись мнения. Как принять решение?", ["Сразу проголосовать","Согласовать цель и критерий, затем сравнить идеи"],1,"Общая цель помогает обсуждать задачу, а не людей."),
    ("Коллега говорит, что расчёт непонятен. Как поступишь?", ["Спрошу, где возник вопрос, и разберу на примере","Перешлю исходную таблицу без пояснений"],0,"Уточняющий вопрос помогает найти трудное место."),
    ("Понимаешь, что не успеваешь к сроку. Что сделаешь?",["Подожду до срока и отчитаюсь","Заранее сообщу о риске и предложу сократить объём"],1,"Раннее предупреждение оставляет время на решение."),
]


@router.get("/skills/quick")
def quick():
    return [{"question":q,"options":choices} for q,choices,_,_ in SOFT]


@router.post("/plan/adjust")
async def adjust(data:Adjust,request:Request):
    snapshot,t,_=resolve(request,data)
    if (len(data.played)>len(t["scene"]) or
        any(not 0<=index<len(scene["choices"]) for index,scene in zip(data.played,t["scene"])) or
        any(i not in (0,1) for i in data.soft) or (data.soft and len(data.soft)!=3)):
        raise HTTPException(422,"Проверь ответы на задания.")
    if not (data.played or data.hours or data.soft or data.correction or data.dismiss or data.confirm):
        raise HTTPException(422,"Нужен результат практики или новый темп.")
    original=t.get("attempt",[])
    if data.played and data.played[:len(original)]!=original:
        raise HTTPException(409,"Эти решения уже учтены. Можно добавить только новые ответы.")
    if data.played:
        t["attempt"]=data.played
    feedback=[]
    misses=set()
    for scene,choice in zip(t["scene"],data.played):
        ok=scene["choices"][choice]["correct"]
        for skill in t["skills"]:
            if skill["name"]!=scene.get("skill"):
                continue
            if not ok:
                misses.add(skill["name"])
            if skill["status"]!="Нет материала":
                skill["status"]="Решено на практике" if ok else "Разобрать ошибку"
            skill["evidence"]=skill["evidence"].split(" Примерка.")[0]+" Примерка. "+scene["choices"][choice]["feedback"]
    if data.soft:
        feedback=[{"correct":x==correct,"why":why} for (_,_,correct,why),x in zip(SOFT,data.soft)]
        t["communication"]=sum(x["correct"] for x in feedback)
        t["exercise"]=("Попроси сокурсника пересказать твой вывод. Уточни, где осталось непонимание."
                       if t["communication"] < 3 else "Объясни результат практики человеку другой специальности и собери отзыв.")
    if misses:
        t["steps"].sort(key=lambda s:(s["id"] not in data.done,s["skill"] not in misses))
        t["advice"]="Потренируй «"+"», «".join(sorted(misses))+"». Ошибки в сценке помогают выбрать тему для практики."
    if data.hours:
        pace(t,data.done,data.hours)
        t.pop("paused",None)
    elif misses and t.get("hours"):
        pace(t,data.done,t["hours"],restart=False)
    reason=t["advice"] if misses or data.hours else "Учли решения заданий. Порядок шагов сохранился."
    portrait_data=snapshot.setdefault("portrait",{})
    if data.correction or data.dismiss or data.confirm:
        previous={track["id"]:track for track in snapshot["tracks"]}
        req,suggestions,reason=calibration.revise(portrait_data,t,snapshot["tracks"],data.correction,data.dismiss,data.confirm)
        from interview import Result
        from routes import decorate
        # Preserve evidence, answer order and scheduled tasks of every retained role.
        new=trajectory.build_plan(req,Result(roles=[r for r in suggestions if r.id not in previous]))
        if new["tracks"]:
            decorate(new,portrait_data)
            await request.app.state.coach.personalize(req,new)
            previous.update({track["id"]:track for track in new["tracks"]})
        snapshot["tracks"]=[previous[r.id] for r in suggestions]
        t=snapshot["tracks"][0]
        if data.correction:
            for role in suggestions:
                previous[role.id]["why"]=role.why
    if data.played or data.soft or data.correction or data.dismiss or data.confirm:
        calibration.refresh_practice(portrait_data,snapshot["tracks"])
    proposal=change(snapshot,t,"Применить изменения")
    proposal["reason"]=reason
    return {"proposal":proposal,"reason":reason,"feedback":feedback,"focus":sorted(misses)}


@router.post("/plan/feed")
def feed(data:Export, request:Request):
    snapshot,t,_=resolve(request,data)
    ignored={s["id"] for s in t["steps"]}
    topics=[s["name"] for s in t["skills"] if s["status"]!="Решено на практике"]
    topics=topics or [s["name"] for s in t["skills"]]
    day=events.today().isoformat()
    seed=int(hashlib.sha256((day+t["id"]).encode()).hexdigest()[:8],16)
    by_topic=[]
    for topic in topics:
        items=trajectory.for_feed(topic,limit=12,exclude=ignored)
        by_topic.append([(topic,x) for x in items])
    cards=[]
    if not t.get("paused"):
        published=opportunities.search_materials(track=t,limit=12)
        for item in published:
            tagged=t["id"] in item.get("roles",[]) or set(topics).intersection(item.get("skills",[]))
            if tagged and item["id"] not in ignored and len(cards)<3:
                cards.append({**item,"reason":"Публикация партнёра"})
                ignored.add(item["id"])
        for i in range(12):
            for lst in by_topic:
                if not lst:
                    continue
                topic,x=lst[(i+seed)%len(lst)]
                if x["id"] in ignored or len(cards)>=9:
                    continue
                cards.append({**x,"reason":trajectory.feed_reason(topic)})
                ignored.add(x["id"])
        # One exploratory card per ten only when there is a verified shared skill.
        for other in snapshot["tracks"]:
            if other["id"]==t["id"] or len(cards)!=9:
                continue
            shared=[s["name"] for s in other["skills"] if s["name"] in topics]
            for skill in shared:
                adjacent=trajectory.for_feed(skill,limit=5,exclude=ignored)
                if adjacent:
                    cards.append({**adjacent[seed%len(adjacent)],"reason":"Для пробы · "+other["title"]+". Общий навык — "+skill,"explore":True})
                    break
    return {"date":day,"materials":cards,"opportunities":opportunities.list_open(t)[:8] if not t.get("paused") else [],"events":sorted(events.schedule(),key=lambda row: events.match(row,t))[:3] if not t.get("paused") else [],
            "school":school(t) if snapshot.get("portrait",{}).get("grade") else None}
