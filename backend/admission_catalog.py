"""Curated undergraduate directory. No personal data, generated links or live calls."""
import json
import re
from functools import lru_cache
from pathlib import Path

from catalogue import BY_ID

CATALOG = Path(__file__).with_name("data") / "admission.json"

# Ordered by subject fit. First alternatives deliberately include different campuses.
# A link between a school interest and a program is advice, never an admissions claim.
_FIRST = {
    "data": "hse-msk-data hse-spb-dataanalytics urfu-alg hse-msk-compds",
    "people": "hse-msk-bba hse-spb-business hse-perm-creativebac hse-msk-digital",
    "service": "hse-msk-ad hse-spb-business hse-perm-communication hse-nn-ibc",
    "finance": "hse-msk-economics hse-spb-economicdata hse-nn-interbac hse-msk-icef",
    "law": "hse-msk-law hse-spb-law hse-nn-law hse-perm-law",
    "design": "hse-msk-design itmo-design hse-nn-nndesign hse-perm-design",
    "content": "hse-msk-journ hse-spb-mediacom hse-nn-dm hse-msk-media",
    "security": "mephi-136 itmo-information_security urfu-sec hse-msk-is",
    "robot": "itmo-robotics_ai hse-msk-dirs urfu-is itmo-computer_systems",
    "dev": "urfu-se itmo-software_engineering hse-msk-se mipt-hsse",
    "qa": "itmo-software_engineering urfu-se hse-perm-ssadp hse-msk-se",
    "systems": "hse-msk-bi hse-perm-isystems itmo-computer_systems urfu-ap",
}

_BY_ROLE = {
    2: "hse-msk-dat hse-spb-economicdata hse-msk-stat",
    4: "innopolis-data spbpu-info hse-msk-compds",
    5: "itmo-ai hse-ai urfu-ai mipt-ai spbu-ml",
    6: "itmo-devops hse-perm-ssadp urfu-se",
    8: "hse-msk-psy hse-spb-soc hse-msk-soc",
    10: "hse-msk-drip urfu-se itmo-software_engineering",
    11: "hse-msk-icef hse-spb-economicdata hse-msk-stat",
    12: "urfu-sec itmo-information_security hse-msk-is",
    16: "hse-msk-drip itmo-design hse-spb-designs",
    17: "hse-msk-bi hse-spb-bi hse-msk-dat",
    19: "itmo-cloud hse-perm-ssadp urfu-is",
    23: "hse-perm-communication hse-nn-ibc hse-msk-ad",
    24: "hse-msk-journ hse-spb-tld hse-nn-philology",
    26: "hse-nn-dm hse-msk-marketing hse-spb-mediacom",
    29: "itmo-devops hse-perm-ssadp mephi-130",
    31: "itmo-computer_systems hse-msk-dirs urfu-is",
}

_INTEREST = {
    "data": "работу с данными и поиск закономерностей",
    "people": "управление проектами и работу с людьми",
    "service": "коммуникацию и работу с клиентами",
    "finance": "экономику и анализ финансовых решений",
    "law": "право и разбор спорных ситуаций",
    "design": "дизайн и визуальные решения",
    "content": "медиа, тексты и продвижение",
    "security": "защиту информации",
    "robot": "робототехнику и устройство техники",
    "dev": "программирование и создание приложений",
    "qa": "проверку качества программ",
    "systems": "проектирование информационных систем",
}

_PRACTICE = {
    "data": "Построй график по открытой таблице и объясни одно наблюдение.",
    "people": "Составь план школьного проекта и раздели задачи между участниками.",
    "service": "Напиши инструкцию для новичка и проверь, всё ли ему понятно.",
    "finance": "Сравни две сметы школьного мероприятия и объясни разницу.",
    "law": "Разбери спорную ситуацию из учебника и обоснуй обе позиции.",
    "design": "Сделай два варианта афиши и проверь, где легче найти дату.",
    "content": "Напиши короткий анонс школьной встречи для двух аудиторий.",
    "security": "Объясни одноклассникам на примерах, как беречь личные данные.",
    "robot": "Нарисуй схему робота и опиши, как он объедет препятствие.",
    "dev": "Собери небольшой калькулятор и проверь его на трёх примерах.",
    "qa": "Составь три проверки для учебного калькулятора.",
    "systems": "Нарисуй путь заявки на запись в школьный кружок.",
}


@lru_cache(maxsize=1)
def _directory():
    return tuple(json.loads(CATALOG.read_text(encoding="utf-8-sig")))


def _role(track):
    key = str(track.get("id", ""))
    return BY_ID.get(int(key)) if track.get("school_area") and key.isascii() and key.isdigit() and len(key) <= 3 else None


def programs_for(track):
    role = _role(track)
    if not role or role.group not in _FIRST:
        return []
    primary = (_BY_ROLE.get(role.id, "") + " " + _FIRST[role.group]).split()
    found = []
    for item in _directory():
        if role.group not in item["groups"]:
            continue
        rank = primary.index(item["id"]) if item["id"] in primary else len(primary)
        priority = (rank, item["groups"].index(role.group), not item["partner"], item["title"], item["city"])
        public = {key: value for key, value in item.items() if key != "groups"}
        if role.group == "qa":
            reason = "Для проверки программ полезно разобраться, как их разрабатывают."
        elif role.group != item["groups"][0]:
            reason = f"Смежная программа для тех, кому интересно изучать {_INTEREST[role.group]}."
        else:
            reason = f"Подходит, если хочешь изучать {_INTEREST[role.group]}."
        found.append((priority, {**public, "reason": reason}))
    return [p for _, p in sorted(found, key=lambda pair: pair[0])]


def selected_program(track, program_id):
    """Resolve the ID in the matching track; never use student-supplied link metadata."""
    return next((p for p in programs_for(track) if p["id"] == program_id), None)


def prepare_steps(track, grade):
    role = _role(track)
    if not role or role.group not in _PRACTICE:
        return []
    if grade == "11 класс":
        review = "Сверь экзамены, сроки и документы в правилах приёма на свой год."
    elif grade in ("9 класс", "10 класс"):
        review = "Посмотри, какие предметы сейчас нужны для поступления. Выбери один для подготовки."
    else:
        review = "Посмотри предметы первого курса. Отметь, какой хочется попробовать в школе."
    return [review, _PRACTICE[role.group], "Перед подачей заявления проверь, открыт ли набор на эту программу."]


_CITIES = {
    "Москва": r"москв\w*|мск",
    "Санкт-Петербург": r"(?:санкт[ -]?)?петербург\w*|спб|питер\w*",
    "Нижний Новгород": r"нижн\w* новгород\w*|нн",
    "Екатеринбург": r"екатеринбург\w*|екб",
    "Пермь": r"перм\w*",
    "Долгопрудный": r"долгопрудн\w*",
    "Иннополис": r"иннополис\w*",
}
_UNIVERSITIES = {
    "НИУ ВШЭ": r"(?:ниу )?вшэ|вышк\w*",
    "ИТМО": r"итмо",
    "МФТИ": r"мфти|физтех\w*",
    "НИЯУ МИФИ": r"(?:нияу )?мифи",
    "СПбГУ": r"спбгу",
    "СПбПУ": r"спбпу",
    "УрФУ": r"урфу",
    "Университет Иннополис": r"иннополис\w*",
}
_TOPIC = re.compile(r"\b(?:поступ\w*|абитури\w*|вуз\w*|университет\w*|егэ|бакалавр\w*|специалитет\w*|"
                    r"приемн\w* комисси\w*|проходн\w* балл\w*|вступительн\w* испытани\w*|куда пойти учиться)\b")
_RESULT = "Для поступления"
_MISSING = "Такой программы в подборке"


def _named(text, names):
    return {label for label, pattern in names.items() if re.search(r"\b(?:" + pattern + r")\b", text)}


def _location_requested(text):
    """Conservative location hints. Ask for clarification instead of guessing a nearby city."""
    for word in re.findall(r"\b(?:в|из|в городе|в г\.|рядом с)\s+([а-я-]+)\b", text):
        if not re.match(r"(?:вуз|университет|школ|класс|колледж|техникум|бакалавр|росси|рф|этом|следующ|новом|"
                        r"сфер|област|направлени|обучени|списк|каталог|стран|город|моем|своем|твоем|ит|бюджет|"
                        r"как|котор|чем|чем-то|них|нем|нее|хорош|наш|люб|лучш|одн|друг|разн|подходящ|местн|"
                        r"недел|день|месяц|год|выходн|эту|этой|эти|проект|команд|резюм|отклик|карт|час)", word):
            return True
    return bool(re.search(r"\b(?:вузы|вузах|университеты|университетах)\s+[а-я-]{3,}(?:ска|ани|города|бурга|града)\b", text))


def school_answer(track, grade, text, program_id=None, previous=""):
    """Only labelled directory records can reach the chat. Return None for other subjects."""
    if not track.get("school_area"):
        return None
    places = _named(text, _CITIES)
    schools = _named(text, _UNIVERSITIES)
    other = bool(re.search(r"\b(?:друг\w*|альтернатив\w*|еще|вместо|все варианты)\b", text))
    compare = bool(re.search(r"\bсравни\w*\b", text))
    online = bool(re.search(r"\b(?:онлайн|удаленно|дистанционн\w*)\b", text))
    partner = "сбер" in text
    follow = previous.startswith((_RESULT, _MISSING))
    if not _TOPIC.search(text) and re.search(
        r"\b(?:материал|событи|стажиров|ваканси|курс|стать|видео|собеседован|резюме|карт|трек|направлени|роль|роли|час)", text
    ):
        return None
    unsupported_place = not places and not schools and _location_requested(text)
    if not (_TOPIC.search(text) or schools or (follow and (
        places or (unsupported_place and re.match(r"^(?:а )?(?:есть )?(?:в|из) ", text)) or other or online or partner or compare
        or re.search(r"\b(?:предмет\w*|сдавать|экзамен\w*|бюджет\w*|цена)\b", text)
    ))):
        return None
    if re.search(r"\b(?:магистратур\w*|аспирантур\w*|колледж\w*|техникум\w*|спо)\b", text):
        return _MISSING + " нет. Здесь есть только бакалавриат и специалитет.", []
    chosen = selected_program(track, program_id)
    options = [
        p for p in programs_for(track)
        if (not places or p["city"] in places)
        and (not schools or p["university"] in schools)
        and (not online or p["online"])
        and (not partner or p["partner"])
        and (not other or p != chosen)
    ]
    if unsupported_place:
        options = []
    if other and follow and not chosen and not (places or schools or online or partner):
        options = options[3:]
    if not options:
        return _MISSING + " по этому направлению нет. Открой «Вузы» и посмотри доступные города.", []
    if chosen in options and not (other or compare or places or schools or partner or online):
        options = [chosen]
        intro = f'{_RESULT} загляни на страницу «{chosen["title"]}» ({chosen["university"]})'
    else:
        intro = _RESULT + (" посмотри эту программу" if len(options) == 1 else " сравни программы вузов")
    instruction = prepare_steps(track, grade)[0]
    if re.search(r"балл|срок|сдавать|бюджет|егэ|экзамен|стоит|цена|стоимост|документ", text):
        instruction = "Условия могут измениться. Проверь требования на свой год на сайте вуза."
    return intro + ". " + instruction, [
        {"id": p["id"], "title": p["title"], "reason": p["university"] + " · " + p["city"], "url": p["url"]}
        for p in options[:3]
    ]
