"""Catalogue-backed study plans, with no external calls or user state.

roles.json and catalog.json come from scripts/prepare_catalog.py. The quotes
in matches.json locate the three selected requirements inside each role.
practice.json is editorial: mini-cases and exercises, NOT partner records.
Each skill has preferred editorial links. Only when they are unavailable
can a skill-specific query use the full corpus with a stricter topic check.
"""

import json
import math
import re
import secrets
import economy
from collections import Counter
from pathlib import Path

from interview import AVOID, Interview, Result, clauses, is_school, positive_clauses, redact


DATA = Path(__file__).with_name("data")


def _read(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


CATALOG = _read("catalog")
ROLES = _read("roles")
MATCHES = _read("matches")
PRACTICE = _read("practice")
SCENES = _read("scenes")


def catalog_item(item_id: str) -> dict | None:
    record = CATALOG.get(item_id)
    return dict(record) if _valid_record(item_id, record) else None


def _valid_record(key, record):
    """Only real, local annotation cards are eligible for the course catalogue."""
    return (isinstance(record, dict) and record.get("id") == key
            and bool(re.fullmatch(r"dev-\d+", key))
            and record.get("url") == f"/api/v1/catalog/{key}"
            and record.get("kind") in {"Статья", "Видео", "Аудио"}
            and all(isinstance(record.get(k), str) and record[k].strip()
                    for k in ("title", "description", "source")))


# A small sparse TF-IDF index over the actual title and full annotation.
# Word prefixes make Russian inflections less sensitive to their endings.
def _norm(text):
    return text.casefold().replace("ё", "е")


def _terms(text):
    return Counter(t[:6] for t in re.findall(r"[a-zа-я0-9+#]+", _norm(text))
                   if len(t) > 2 or t in {"ml", "ux", "ui", "js", "би"})


def _vector(terms, idf):
    vec = {w: (1 + math.log(n)) * idf[w] for w, n in terms.items() if w in idf}
    norm = math.sqrt(sum(x * x for x in vec.values())) or 1
    return {w: x / norm for w, x in vec.items()}


def _index():
    corpus, counts = {}, Counter()
    for key, row in CATALOG.items():
        terms = _terms(row["title"] + " " + row["kind"])
        terms.update(terms)
        terms.update(_terms(row["description"]))
        corpus[key] = terms
        counts.update(terms.keys())
    idf = {k: 1 + math.log((len(corpus) + 1) / (n + 1)) for k, n in counts.items()}
    return idf, {k: _vector(t, idf) for k, t in corpus.items()}


IDF, INDEX = _index()


def _cos(query, row):
    return sum(value * row.get(word, 0) for word, value in query.items())


def _retrieve(case, context, used, *, fallback=""):
    query = _vector(_terms(case["name"] + " " + case["assignment"]), IDF)
    candidates = []
    for order, n in enumerate(case["rows"]):
        key = f"dev-{n}"
        if key in used or key not in INDEX or not _valid_record(key, CATALOG.get(key)):
            continue
        vector = INDEX[key]
        # Prioritise the student's topics over a small editorial tie-break.
        score = _cos(query, vector) + 1.8 * _cos(context, vector) + .065 / (order + 1)
        candidates.append((score, key))
    if candidates:
        return max(candidates)[1]
    return _reserve(case, fallback, used)


# Free search uses the same documents as the plan, with stricter lexical
# anchors. Short aliases and English technical terms never use prefix matching.
STOP = set("""
    как что мне это для без есть откуда уже при где или про для почему когда
    нужен нужна нужно нужны надо дайте дай найди найти ищу покажи
    можно помоги хочу узнать материалы материал материалов тему темы теме
    подборка подборку изучить изучаю прочитать почитать посмотреть новых
    предложи предложите посоветуй порекомендуй статья статью статьи статей
    урок уроки видео аудио текст очень информацию уметь умею умеешь умеет начинающих
    подробнее связанный стать сделать научиться расскажи чтение
    все что-нибудь только другой расскажите рассказывать подходит подбери
    этом того так который чтобы вдруг какой какая какие зачем
    помогите привет затем еще если ведь сразу устроены устроено устроена
    пользоваться использую применять использовать изучение пройти разобрать
    разобраться работать работе работы работу работа помощью интересно
    интересуют научи хотела хотелось хочется можешь пожалуйста навыки
    навык основы изучения помогут повысить освоить
    примеры уровень практику изучать больше другое подскажи подскажите
    подходящий подходящая подходящую подходящие полезные полезный полезную
""".split())
KIND = {"статья": "Статья", "видео": "Видео", "аудио": "Аудио"}
TOKEN = re.compile(r"[a-z0-9+#]+|[а-я0-9]+")
ALIASES = {
    "питон": "python", "эксель": "excel", "тайпскрипт": "typescript",
    "эйчар": "hr", "джаве": "java", "джава": "java", "андроид": "android",
    "джаву": "java", "джавы": "java", "фигма": "figma", "гит": "git",
    "питоне": "python", "экселе": "excel", "табло": "tableau", "докер": "docker",
    "джанго": "django", "фигме": "figma", "скрам": "scrum",
}
TECHNICAL = {term for case in PRACTICE.values() for term in case["terms"]
             if term.isascii() and term.isalpha()} | {"html", "css", "power", "bi", "qgis", "tableau", "venv"}
CONCEPTS = {
    r"\bвиртуальн\w*\s+окружени\w*\b": "venv",
    r"\bсистем\w*\s+контроля\s+версий\b": "git",
    r"\bмашинн\w*\s+обучени\w*\b": "ml",
    r"\bискусственн\w*\s+интеллект\w*\b": "ai",
}


def _keywords(text):
    result = set()
    text = _norm(text)
    for expr, canonical in CONCEPTS.items():
        text = re.sub(expr, canonical, text)
    for token in TOKEN.findall(text):
        if token in STOP or token.isdecimal() or (len(token) <= 2 and token not in {"ml", "ux", "ui", "js", "би", "hr", "ai", "it", "bi", "qa"}):
            continue
        token = ALIASES.get(token, token)
        if token.startswith("закономер"):
            result.add("закономерность")
        elif token.startswith("проектир"):
            result.add("проектирование")
        elif token.startswith("закон"):
            result.add("закон")
        elif re.fullmatch(r"данн(?:ые|ых|ыми|ым)", token):
            result.add("данн")
        else:
            # Keep singular and plural forms like «стадия/стадии/стадиях»
            # together even when their endings fall within the first six letters.
            stem = re.sub(r"и(?:я|ю|и|й|ей|ям|ях|ями)$", "и", token)
            result.add(token if token.isascii() else stem[:6])
    if "данн" in result and "закономерность" in result:
        result.difference_update({"искать", "закономерность"})
        result.add("анализ")
    return result


def _terms_by_field(item):
    return (_keywords(item["title"]), _keywords(item["description"]))


_FIELDS = {k: _terms_by_field(item) for k, item in CATALOG.items()}
_INDEXED = {k: (item["title"], item["description"]) for k, item in CATALOG.items()}
_DF = Counter(term for title, body in _FIELDS.values() for term in title | body)


def _search(text, kind, exclude):
    """Return a deterministic shortlist. No plausible results is a valid outcome."""
    words = _keywords(text)
    if not words:
        return []
    turn = economy.current.get()
    if turn is None:
        return _score(words, kind, exclude)
    turn.searches += 1
    # Store only IDs. Include mutable catalogue state in the key. Partner postings
    # live elsewhere and are re-read on each request, including withdrawals.
    version=hash(tuple((k, row.get("title"), row.get("description"), row.get("kind"), row.get("source"),row.get("id"),row.get("url"))
                       for k,row in CATALOG.items() if isinstance(row,dict)))
    key=economy.cache_key("material",version,sorted(words),kind,sorted(exclude))
    if key and (hit:=economy.retrieval.get(key,economy.ttl())) is not None:
        turn.search_hits += 1
        return list(hit)
    results=_score(words,kind,exclude)
    if key:
        economy.retrieval.put(key,tuple(results))
    return results


def _score(words, kind, exclude):
    required = words & TECHNICAL
    weights = {word: 1 + math.log((len(_INDEXED) + 1) / (1 + _DF[word])) for word in sorted(words)}
    full = sum(weights.values())
    scored = []
    for key, row in CATALOG.items():
        if key in exclude or not _valid_record(key, row) or kind and row["kind"] != kind:
            continue
        fields = (_FIELDS[key] if _INDEXED.get(key) == (row["title"], row["description"])
                  else _terms_by_field(row))
        title, body = fields
        # A prototype of a Python assistant and an ensemble of models are
        # incidental mentions, not tutorials in visual design.
        if words & {"протот","композ"} and not (words & {"протот","композ"}) <= title:
            if not ({"модел","python","ассист","голосо","ансамб","скрипт"} & words):
                continue
        if required and not required.issubset(title | body):
            continue
        present = [word for word in weights if word in title or word in body]
        if not present:
            continue
        coverage = sum(weights[word] for word in present) / full
        if coverage < .50 or (len(words) > 1 and len(present) == 1):
            continue
        in_title = sum(weights[word] for word in present if word in title) / full
        # A mention in a long description is weaker than a matching title.
        score = coverage + .7 * in_title - .003 * min(25, len(title))
        scored.append((score, key))
    return [key for _, key in sorted(scored, key=lambda hit: (-hit[0], hit[1]))]


def search_catalog(text: str, *, kind: str | None = None, limit: int = 5, exclude=()) -> list[dict]:
    """Search the current partner catalogue. Never present an article as a vacancy."""
    query = " ".join(positive_clauses(text[:1600]))
    if re.search(r"\b(?:стажиров|ваканс|мероприяти|вебинар|курс(?:ы|а|у|ов|ах|ам|ом)?\b)", query):
        return []
    if kind:
        kind = KIND.get(kind.casefold())
        if kind is None:
            return []
    elif re.search(r"\bстать(?:я|и|ю|ей|ях)\b", query):
        kind = "Статья"
    elif re.search(r"\bвидео\b", query):
        kind = "Видео"
    elif re.search(r"\bаудио\b", query):
        kind = "Аудио"
    # Distinct topics joined by «и» should not crowd one another out.
    # Preserve a multiword concept (e.g. «доходы и расходы») when available.
    excluded = set(exclude)
    ids = _search(query, kind, excluded)
    if re.search(r"\s+(?:и|или)\s+", query) and len(ids) < limit:
        groups = [_search(part, kind, excluded) for part in re.split(r"\s+(?:и|или)\s+", query)[:3] if _keywords(part)]
        for i in range(min(max(0, limit), 30)):
            for group in groups:
                if i < len(group) and group[i] not in ids:
                    ids.append(group[i])
    return [dict(CATALOG[key]) for key in ids[:max(0, min(limit, 30))]]


# Some topics have broader vocabulary in the interview than in material titles.
# Narrow the reserve to a concrete subject, especially for overloaded acronyms.
RESERVE_TERMS = {
    "sql": ("sql",), "excel": ("excel", "power query"), "viz": ("визуализац", "tableau", "дашборд", "power bi", "matplotlib"),
    "python": ("python", "pandas"), "java": ("java", "spring"), "js": ("javascript", "typescript", "react", "vue"),
    "law": ("правовы", "юридич", "законодательств"), "ml": ("машинное обучение", "классификац", "scikit"),
    "design": ("композиц", "типограф", "иллюстрац"), "check": ("тест-кейс", "тестирован", "чек-лист"),
    "db": ("хранилищ", "субд", "баз данных", "postgresql"), "hr": ("собеседован", "подбор персонала"),
    "market": ("облигаци", "ценны", "инвестиц", "фондов"), "copy": ("копирайт", "сторителл"),
    "privacy": ("конфиденц", "персональных данных"), "api": ("rest api", "postman"),
}
_SKILL_IDS = {case["name"]: key for key, case in PRACTICE.items()}

# A nearby example can support a practical task. Its label must make clear
# that the source itself does not teach the requested software or discipline.
RELATED = {
    "design":"Пример бренда для эскиза",
    "prototype":"Процесс создания продукта",
    "mobile":"Разработка приложения",
    "hardware":"Пример умного дома",
    "ux":"Работа с запросом пользователя",
}


def for_feed(name, *, exclude=(), limit=12):
    """Editorial matches first. Additional records require a precise title match."""
    key=_SKILL_IDS.get(name)
    if not key:
        return []
    chosen={}
    for row in PRACTICE[key]["rows"]:
        uid=f"dev-{row}"
        if uid not in exclude and (item:=catalog_item(uid)):
            chosen[uid]=item
    terms=_keywords(name)
    if terms and key not in RELATED:
        for item in search_catalog(name,limit=30,exclude=set(exclude)|set(chosen)):
            # Never infer a new training resource from an ambiguous word or
            # from an annotation alone. Rely on reviewed mappings instead.
            if not terms.issubset(_keywords(item["title"])):
                continue
            if len(terms)==1 and not (terms & TECHNICAL):
                continue
            if key=="sql" and not re.search(r"\b(?:запрос|sql\b|select\b|таблиц|субд)",_norm(item["description"])):
                continue
            chosen[item["id"]]=item
    return list(chosen.values())[:limit]


def feed_reason(name):
    return RELATED.get(_SKILL_IDS.get(name),"Для навыка «"+name+"»")


def _reserve(case, text, used):
    """Require the skill in the title plus corroboration in the body or request."""
    skill = _SKILL_IDS.get(case["name"])
    terms = RESERVE_TERMS.get(skill, (case["name"],))
    query = _keywords(text)
    candidates = []
    for key, row in CATALOG.items():
        if key in used or not _valid_record(key, row):
            continue
        title, body = _norm(row["title"]), _norm(row["description"])
        if not any(_has_term(title, _norm(term)) for term in terms):
            continue
        # A Java app called "SQL-блокнот" is not a lesson in writing queries.
        if skill == "sql" and not re.search(r"\b(?:запрос|sql\b|select\b|таблиц|субд)", body):
            continue
        title_keys, body_keys = _terms_by_field(row)
        common = query & (title_keys | body_keys)
        repeated = any(_has_term(body, _norm(term)) for term in terms)
        if not repeated and not query.intersection(title_keys):
            continue
        score = 2 * len(query & title_keys) + len(common) + int(repeated)
        candidates.append((score, key))
    return max(candidates)[1] if candidates else None


def material_for_skill(name: str, query: str = "") -> dict | None:
    key = _SKILL_IDS.get(name)
    if key is None:
        return None
    text = " ".join(positive_clauses(query[:1600]))
    item_id = _retrieve(PRACTICE[key], _vector(_terms(text), IDF), set(), fallback=text)
    return catalog_item(item_id) if item_id else None


# Alternate requirements are also verbatim matches in the same source role.
# A relevant existing example can replace a generic introductory task.
ALTERNATES = {
    "3": ("present", {"excel": "Excel", "python": "Python", "stats": "статистики"}),
    "4": ("spark", {"python": "Python", "sql": "SQL"}),
    "9": ("team", {"sql": "SQL", "git": "Git"}),
    "14": ("git", {"api": "REST API", "sql": "SQL"}),
    "17": ("sql", {"excel": "Excel"}),
    "20": ("crypto", {"sql": "SQL"}),
    "26": ("copy", {"excel": "Excel"}),
    "34": ("critical", {"sql": "SQL", "api": "API"}),
}

NEGATIVE = re.compile(r"\b(?:не\s+(?:уме|зна|работ|проб|дела|изуч|польз|писа|пиш|владе|получ|использ|знаком|осво|разбира)|нет опыта|без опыта|никогда)")
INTENT = re.compile(r"\b(?:хочу|планирую|хотелось|мечтаю|интересует|научиться|буду)\b")
NUMERICAL = {"excel", "finance", "stats", "market", "invest", "viz", "performance", "credit"}
LOGICAL = {"logic", "critical", "check", "sql", "system", "etl", "api", "report", "debug"}


def _has_term(text, term):
    if term == "закон":
        return bool(re.search(r"\bзакон(?!омер)", text))
    if term == "договор":
        return bool(re.search(r"\bдоговор(?!и|ю)", text))
    boundary = r"\b" if len(term) <= 3 or term.isascii() else ""
    return bool(re.search(r"\b" + re.escape(term) + boundary, text))


def _mentions(text, case):
    return any(_has_term(text, _norm(term)) for term in case["terms"])


def _experience(req):
    examples, missing = {}, set()
    for answer in req.answers:
        if is_school(req) and answer.id == "experience":
            # The school branch asks about a desired project, not past evidence.
            continue
        for part in clauses(answer.text):
            if not part.strip():
                continue
            for key, case in PRACTICE.items():
                if not _mentions(part, case):
                    continue
                if NEGATIVE.search(part):
                    missing.add(key)
                    examples.pop(key, None)
                elif answer.id in ("experience", "behavior") and not INTENT.search(part) and not AVOID.search(part):
                    missing.discard(key)
                    examples[key] = answer.id
    return examples, missing


def _select_skills(role_id, examples):
    matches = MATCHES[role_id].copy()
    if role_id in ALTERNATES:
        slot, options = ALTERNATES[role_id]
        if slot not in examples:
            for new, quote in options.items():
                if new in examples:
                    matches.pop(slot)
                    matches[new] = quote
                    break
    return matches


def _skill(role_id, key, quote, examples, missing, tests):
    doc = ROLES[role_id]
    section = "Hard" if quote in doc["Hard"] else "Soft"
    if quote not in doc[section]:
        raise ValueError(f"Нет требования в профиле {role_id}")
    name = PRACTICE[key]["name"]
    # The supporting source is separate from the student's self-report.
    source = f"Должностные.docx, №{role_id} · {section} «{quote}»."
    if key in examples:
        status = "Есть пример"
        note = "Из ответа о работе в команде." if examples[key] == "behavior" else "Из ответа об опыте."
        note += " Уровень пока не проверен."
    elif key in missing:
        status = "Развить"
        note = "В ответе отмечено, что практики пока нет."
    else:
        status = "Проверить"
        note = "В беседе пока нет примера."
        if tests and key in NUMERICAL and tests.numeric is not None:
            note = f"Числовой тест {tests.numeric:g}/12. Нужен пример применения."
        elif tests and key in LOGICAL and tests.logic is not None:
            note = f"Логический тест {tests.logic:g}/10. Нужен пример применения."
    return {"name": name, "status": status, "evidence": note + " " + source}


# The introductory activity is our own exercise. The linked item remains a
# verbatim catalogue reference, including its type. Missing items are skipped.
SCHOOL_INTRO = {
    "viz": (515, "Возьми просмотры пяти постов за одинаковый срок. Нарисуй график и выдели самое большое изменение."),
    "copy": (169, "Расскажи о школьном событии в двух предложениях. Проверь, понятна ли история другу."),
    "present": (511, "Покажи график однокласснику. Объясни один вывод и что ещё нужно проверить."),
    "smm": (386, "Придумай две первые строки для поста. Спроси, по какой из них понятнее тема."),
    "feedback": (190, "Дай однокласснику прочитать текст и попроси назвать одно непонятное место."),
    "team": (533, "Выберите с друзьями тему школьного проекта и договоритесь, кто что подготовит."),
    "python": (205, "Подумай, какую повторяющуюся задачу можно поручить программе. Опиши её по шагам."),
    "design": (399, "Нарисуй афишу школьного кружка. Проверь, видны ли с первого взгляда время и тема встречи."),
    "research": (413, "Спроси двух друзей, как они выбирают кружки. Найди один общий мотив."),
    "system": (522, "Разбери путь от выбора кружка до первого занятия. Какой этап можно улучшить?"),
    "logic": (362, "Запиши три аргумента за новый кружок. Какие из них можно проверить?"),
}
SCHOOL_SEQUENCE = {"3": ("viz","present","stats"),"24":("copy","smm","feedback")}
SCHOOL_SCENES = {
    "viz":("За три недели у постов 40, 90 и 60 просмотров. Как показать изменение?",
           ("Нанести три значения по неделям на одну шкалу","На общей шкале хорошо видны и рост, и спад."),
           ("Показать только среднее число просмотров","Среднее скрывает то, как менялись просмотры."),
           ("Написать общее число просмотров за три недели","Сумма скроет разницу между неделями.")),
    "present":("Друг решил, что просмотры выросли благодаря новому заголовку. Что скажешь?",
           ("Рост виден, но нужно сравнить похожие посты с разными заголовками","Ты отделяешь наблюдение от предположения о причине."),
           ("Новый заголовок точно сработал","Могли повлиять время выхода и тема поста."),
           ("Один удачный пост доказывает, что дальше просмотры только вырастут","Данных пока недостаточно для такого прогноза.")),
    "stats":("У поста А 10 реакций на 100 просмотров, у Б 15 на 300. Где доля реакций выше?",
           ("У поста А","На 100 просмотров приходится 10 реакций у А и 5 у Б."),
           ("У поста Б","У Б больше реакций, но в три раза больше просмотров."),
           ("У обоих поровну","10 из 100 и 15 из 300 дают разные доли.")),
}


def _scene(case,key,pos,role_id,school):
    if school and key in SCHOOL_SCENES:
        question,*answers=SCHOOL_SCENES[key]
        options=[{"text":text,"feedback":reason,"correct":i==0} for i,(text,reason) in enumerate(answers)]
        intro="Ты разбираешь статистику школьного блога."
    else:
        options=[dict(choice) for choice in case["choices"]]
        question, intro=case["prompt"], SCENES[role_id]
        if school and role_id=="24":
            intro="Ты готовишь анонс школьной встречи для блога."
            question=question.replace("Первокурсники","Одноклассники")
    secrets.SystemRandom().shuffle(options)
    return {"prompt":(intro+" " if pos==0 else "")+question,"choices":options,
            "skill":case["name"],"daypart":("Утро","День","Вечер")[pos]}


def _step(item,case,task,source):
    return {**{field:item[field] for field in ("id","kind","url","title","source")},
            "description":task,"skill":case["name"],"match":source}


def _track(role, req, examples, missing, context, text=""):
    skills, steps, scene, used = [], [], [], set()
    matched = _select_skills(role.id, examples)
    school = is_school(req)
    if school and role.id=="3":
        matched = {"viz":"визуализации данных","present":"презентации результатов","stats":"статистики"}
    # Start with the area the student explicitly wants help with. Put examples
    # already supplied last, so they can be used as checks, not beginner work.
    def priority_key(key):
        # A lower fraction of solved items suggests an earlier practice task.
        # It never changes role eligibility or certifies a professional skill.
        fraction = 1.0
        if req.tests and key in NUMERICAL and req.tests.numeric is not None:
            fraction = req.tests.numeric / 12
        if req.tests and key in LOGICAL and req.tests.logic is not None:
            fraction = req.tests.logic / 10
        return key not in missing, key in examples, fraction

    priority = sorted(matched, key=priority_key)
    if school:
        priority=list(SCHOOL_SEQUENCE.get(role.id, sorted(priority,key=lambda key:key not in SCHOOL_INTRO)))
    continuation=[]
    for pos, key in enumerate(priority):
        case = PRACTICE[key]
        skill = _skill(role.id, key, matched[key], examples, missing, req.tests)
        task = case["assignment"]
        if key == "mobile":
            task = task.replace("по SDK", f"по {matched[key]}")
        if key in examples:
            task = "На своём примере проверь навык. " + task
        skills.append(skill)
        scene.append(_scene(case,key,pos,role.id,school))
        starter = SCHOOL_INTRO.get(key) if school else None
        if school and key=="stats":
            starter=(76,"Сравни долю реакций у двух постов. Почему одного числа просмотров недостаточно?")
        preferred = f"dev-{starter[0]}" if starter else None
        if preferred and preferred not in used and catalog_item(preferred):
            item_id,task=preferred,starter[1]
        else:
            item_id = _retrieve(case, context, used, fallback=text)
        if item_id is None:
            skill.update(status="Нет материала", practice=task,
                         evidence="В каталоге нет подходящей записи. " + skill["evidence"])
            continue
        used.add(item_id)
        item = CATALOG[item_id]
        source = "intro" if item_id==preferred else "curated" if int(item_id[4:]) in case["rows"] else "search"
        steps.append(_step(item,case,task,source))

    # Keep only concrete references in the extended route. An optional fourth
    # step cannot displace or invalidate a genuine step from the first three.
    for key in priority:
        if len(steps)<3:
            break
        case=PRACTICE[key]
        choices=[f"dev-{n}" for n in case["rows"] if f"dev-{n}" not in used and catalog_item(f"dev-{n}")]
        if choices:
            extra=max(choices,key=lambda ident:_cos(context,INDEX.get(ident,{})))
            used.add(extra)
            continuation.append(_step(CATALOG[extra],case,RELATED.get(key,"Сравни два подхода и доработай свой пример."),"curated"))

    if school and role.id in SCHOOL_SEQUENCE and steps:
        context_task=steps[0]["description"]
    else:
        context_task=role.next

    return {"id": role.id, "title": role.title, "why": role.why, "next": context_task,
            "skills": skills, "steps": steps, "scene": scene, "continuation":continuation}


def build_plan(req: Interview, result: Result) -> dict:
    examples, missing = _experience(req)
    text = " ".join([redact(req.education.area)] + [p for a in req.answers for p in positive_clauses(a.text)])
    context = _vector(_terms(text), IDF)
    tracks = [_track(role, req, examples, missing, context, text) for role in result.roles
              if role.id in ROLES and role.id in MATCHES]
    # The supplied sheet has annotations only. No schedule can be inferred.
    return {"tracks": tracks, "event": None}
