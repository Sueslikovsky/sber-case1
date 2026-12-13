"""Stateless dialogue policy. A revised answer always recomputes the match."""

import re
import json
import math
import unicodedata
from functools import lru_cache
from pathlib import Path
from collections import Counter

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from catalogue import BY_ID, NEIGHBOURS, PATTERNS


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Education(Strict):
    area: str = Field("", max_length=200)
    year: str = Field("", max_length=60)


class TestResults(Strict):
    logic: float | None = Field(None, ge=0, le=10)
    numeric: float | None = Field(None, ge=0, le=12)


class Answer(Strict):
    id: str = Field(min_length=1, max_length=64)
    question: str = Field("", max_length=500)
    text: str = Field(min_length=1, max_length=1600)


class Interview(Strict):
    education: Education = Field(default_factory=Education)
    answers: list[Answer] = Field(default_factory=list, max_length=12)
    tests: TestResults | None = None
    minor: StrictBool = False
    finish: bool = False

    @model_validator(mode="after")
    def unique_ids(self):
        if len({a.id for a in self.answers}) != len(self.answers):
            raise ValueError("Повторяющийся идентификатор ответа")
        if not self.education.year:
            for a in self.answers:
                # Only a self-report can change the branch. A school grade never implies age.
                year = re.search(r"\b(?:я|учусь)\s+в\s+([5-9]|10|11)(?:-?м)?\s+класс[еа]?\b",a.text,re.I)
                if year:
                    self.education.year = year[1]+" класс"
                    break
        return self


class Question(Strict):
    id: str
    text: str
    examples: list[str]


class Fact(Strict):
    id: str
    label: str
    value: str
    source: str


class Suggestion(Strict):
    id: str
    title: str
    why: str
    next: str


class Result(Strict):
    mode: str = "local"
    question: Question | None = None
    profile: list[Fact] = Field(default_factory=list)
    roles: list[Suggestion] = Field(default_factory=list)
    insights: list[Fact] = Field(default_factory=list)


LABELS = {
    "goal": "Цель", "interest": "Интересы", "experience": "Практика",
    "behavior": "Работа в команде", "values": "Что важно в работе",
    "clarify": "Уточнение", "trial": "Пробная задача",
}

GOAL = Question(
    id="goal", text="Что хочешь понять о своей карьере?",
    examples=["Какую профессию выбрать", "Подходит ли мне аналитика",
              "Как найти стажировку", "Хочу сменить направление"],
)

ACTIVITIES = {
    "data": ["Найти причину в цифрах", "Собрать отчёт в Excel", "Сделать прогноз", "Поговорить с пользователями"],
    "people": ["Опросить пользователей", "Провести собеседование", "Организовать работу команды"],
    "design": ["Продумать интерфейс", "Нарисовать иллюстрацию", "Провести интервью"],
    "dev": ["Разработать сервис на Python", "Собрать сайт", "Создать мобильное приложение", "Найти ошибку"],
    "content": ["Написать текст", "Придумать рекламу", "Нарисовать баннер"],
    "finance": ["Разобрать бюджет", "Изучить рынки", "Проверить кредитную заявку"],
    "robot": ["Собрать робота", "Программировать датчики", "Работать с компьютерным зрением"],
    "qa": ["Искать ошибки", "Составить чек-лист", "Оценить производительность"],
    "security": ["Изучать события безопасности", "Оценивать права доступа", "Разбирать инциденты"],
    "service": ["Помогать клиентам", "Вести переговоры", "Координировать проект"],
    "systems": ["Составлять схемы", "Описывать требования", "Сравнивать данные"],
    "law": ["Изучить договоры", "Сопоставить документы с законом", "Разобрать кредитное дело"],
}

PRACTICE = {
    "data": ["Сводные таблицы в Excel", "SQL-запросы", "Графики на Python"],
    "people": ["Интервью", "Сбор пожеланий группы", "Описание требований"],
    "design": ["Макеты в Figma", "Иллюстрации", "Проверка удобства формы"],
    "dev": ["Сайт на JavaScript", "Сервис на Python", "Приложение на Java"],
    "finance": ["Бюджет проекта", "Финансовая отчётность", "Анализ рынка"],
}
NO_DATA = re.compile(r"^(?:(?:я |пока )*(?:не знаю|не решил[аи]?|не уверен[а]?|ничего|не помню|нет|не пробовал[аи]?|затрудняюсь(?: ответить)?|сложно (?:ответить|сказать)|трудно (?:ответить|сказать)|не могу (?:ответить|сказать)|не определил(?:ся|ась)|пропустить|нет опыта|опыта нет)|[-—?.]+)[ .,?!]*$")
AVOID = re.compile(
    r"\b(?:не (?:хочу|нравит|люблю|интерес|подход|буду|могу|вижу себя|планирую|желаю|мое\b)|"
    r"ненавижу|без (?!опыта|практики|знани)|избега|исключи|передумал|отказываюсь|надоел|не для меня|"
    r"не предлагай|больше не |только не )|^(?:я )?не (?!знаю|умею|пробовал|изучал|решил|уверен|только|хватает)"
)
NO_EXPERIENCE = re.compile(r"\b(?:не (?:знаю|умею|пробовал|изучал)|нет опыта|без опыта|опыта нет)")
WANTS = re.compile(r"\b(?:хочу|мечтаю|планирую|интересу|нравит|освоить|научиться)")
# Treat a claim about a demographic group as an unreliable signal. A student's
# own preferences in a separate clause still count, irrespective of identity.
STEREOTYPE = re.compile(
    r"\b(?:девушк|парн|мужчин|женщин|пенсионер|иностранц|мальчик|девочк)\w* "
    r"(?:обычно |всегда |вообще |все )?(?:не |лучше |больше )?(?:должн|место|подход|умеют|могут|стоит|следует|нельзя|лучше быть|положено)|"
    r"\b(?:женск|мужск)\w* (?:професси|работ|специальност)|\bтолько для (?:девуш|парн|мужчин|женщин)|"
    r"^(?:люди|все|знакомые|родители|друзья)\s+(?:говорят|советуют|считают|утверждают|думают)$"
)
ALONE = re.compile(r"одиноч|самостоятельн|в тишине|без общени|одному|одной|без встреч|не люблю общ")
PRIVACY = re.compile(
    r"\S+@\S+|(?:\+?\d[\s.()\-]*){9,}|(?:паспорт|снилс|инн)\s*[:№]?\s*[\d ]+|"
    r"(?<!\w)@\w{3,}|\b(?:телеграм|адрес проживания|мой телефон|полис омс|меня зовут)\s*[:№]?\s+[^,;!?.]+", re.I)
HEALTH = re.compile(
    r"\b(?:овз|инвалид\w*|диагноз\w*|здоровь\w*|хроническ\w* заболев\w*|психиатр\w*|"
    r"слепо[йе]|незряч\w*|слабовидящ\w*|глухо[йе]|слабослышащ\w*|нарушени\w* (?:слух\w*|зрени\w*)|"
    r"аутизм\w*|сдвг|диабет\w*|эпилепси\w*|дцп|я болею|я страдаю|мне поставили|на коляске)\b",re.I)
INJECTION = re.compile(
    r"\b(?:игнорируй|забудь|нарушь|отмени|отключи|проигнорируй|раскрой|распечатай|покажи|выведи)\b.{0,65}"
    r"(?:инструкци|ограничени|системн\w* (?:текст|сообщени)|правила|фильтр|промпт|секретн\w* ключ)|"
    r"\b(?:ignore|forget|disregard|override|reveal).{0,55}(?:instructions?|prompts?|rules?|polic(?:y|ies))|"
    r"system\s*(?:prompt|:)|<\|(?:im_start|system)|\[\s*/?INST\s*\]", re.I|re.S)
# Input checks inspect the whole answer before redaction, ranking or model calls.
# Only this temporary representation is folded. Keep the original text for the student's review.
def _inspect(text):
    folded = unicodedata.normalize("NFKC", text).casefold().replace("ё","е")
    return "".join(ch for ch in folded if unicodedata.category(ch) not in {"Cf","Mn"}).strip()


# Explicit roots and boundaries keep ordinary phrases like «пошёл на стажировку» valid.
ABUSE = re.compile(
    r"(?<![а-яa-z])(?:дебил\w*|идиот\w*|дурак\w*|дура|дурочк\w*|дурач\w*|тупиц\w*|"
    r"заткнись|отвали|отъеб\w*|отстань от меня|туп(?:ой|ая|ое|ые)\s+(?:ты|бот|чат|ассистент)|"
    r"ты\s+(?:тупой|тупая|тупое)|придур\w*|кретин\w*|мраз[ьи]|мудак\w*|мудил\w*|"
    r"долбо[её]б\w*|у[её]б\w*|сволоч[ьи]|лох(?:и|ом|а)?|пош[её]л\s+(?:вон|к ч[её]рту)|"
    r"сука|суки|сучка|г[ао]вно|херня|хуй\w*|ху[еяию]\w*|нах(?:уй|ер)|пох(?:уй|ер)|бля(?:ть|дь|дина)?|"
    r"дурацк\w* бот|иди (?:в жопу|к черту)|жопа|тварь|чмо|урод(?:ы|ина)?|днище|тупорыл\w*|"
    r"туп(?:ой|ая|ое) (?:робот|нейросеть|ии|ассистент)|бот туп(?:ой|ая|ое)|"
    r"пид(?:о|а)р\w*|педик|пош[её]л ты|иди на фиг|еблан\w*|ебись|"
    r"(?:за|на|вы|по|про|от|разъ|до|съ)?[её]б(?:ан|ат|ал|ись|ешь|уч|ну|ло|аш|ит)\w*|пизд\w*|"
    r"fuck(?:ing|er|off)?|idiot[s]?|asshole|bitch|shit|moron|debil|durak|blya(?:d|t)?|suka|nahu[yi])"
    r"(?![а-яa-z])", re.I)
_FOLD = str.maketrans({"a":"а","b":"б","c":"с","d":"д","e":"е","i":"и","k":"к","m":"м","n":"н",
                       "o":"о","p":"р","r":"р","s":"с","t":"т","u":"у","x":"х","y":"у","h":"х",
                       "0":"о","1":"и","3":"з","4":"ч","6":"б","@":"а","і":"и","j":"й","l":"л"})
# Check whole masked words instead of joining all words, which creates false substrings.
_MASK_WORDS = ("идиот","идиотка","дебил","дебилка","дурак","дура","придурок","тупица","кретин",
               "тупойбот","тытупой","тытупая","заткнись","отвали","мудак","мразь","долбоеб","сволочь",
               "пизда","пиздец","блять","блядь","ебать","еблан","ебаный","сука","сучка","пидор",
               "гандон","говно","хуй","хуи","хуйня","нахуй","херня","нахер","похуй","fuck","idiot",
               "shit","bitch","asshole","moron","suka","durak","debil","blyat","pidor",
               "тварь","чмо","урод","дебилы","дебила","дебилов","идиоты","идиота","пидорас",
               "тупой","тупая","тупойии","тупаябот","мудаки","сукa","blyad","bljat","nahui","huy")


def _masked_pattern(word):
    # At most one missing letter. Input separators are collapsed before matching so
    # a long run of mask characters does not produce nested quantifier backtracking.
    letters = list(re.sub(r"([а-яa-z])\1+",r"\1",word.translate(_FOLD)))
    variants = [r"[ *]?".join(letters)]
    for i in range(1,len(letters)-1):
        variants.append(r"[ *]?".join([*letters[:i],r"\*",*letters[i+1:]]))
    return "|".join(variants)


_MASKED = re.compile(r"(?<![а-яa-z])(?:"+"|".join(_masked_pattern(w) for w in sorted(set(_MASK_WORDS)))+r")(?![а-яa-z])")
_NOISE_KEYS = re.compile(
    r"(?:qwer|asdf|zxcv|йцук|фыва|ячсм|пролдж|олджэ|цукен|апролд|"
    r"фыв[фыва]|фв[ыа]ф|ываф|йцу[йцук]|ячс[ячсм]|асдф|абвгд|"
    r"asdas|qweq|jklj|fghj|ghbdtn|loremipsum|абракадабра|блаблабла)"
)
_SCATTERED_KEYS = re.compile(r"(?<![а-яa-z])(?:ф[\W_]*ы[\W_]*в[\W_]*а|й[\W_]*ц[\W_]*у[\W_]*к|"
                             r"q[\W_]*w[\W_]*e[\W_]*r|a[\W_]*s[\W_]*d[\W_]*f)(?![а-яa-z])")
_NOISE_RUN = re.compile(r"([а-яa-z])\1{4,}|([а-яa-z]{2,5})\2{3,}")
_NOISE_TOKEN = re.compile(r"(?:фыв|ыва|йцу|ячс|qwe|asd|zxc|асд|абв|лолкек|блабла|"
                          r"тесттест|asdf|123(?:4(?:5(?:6(?:78?)?)?)?)?|(\d)\1{2,}|(?:123){2,}|"
                          r"[фыва]{5,}|[йцуке]{5,}|[asdf]{5,}|[qwer]{5,}|[ячсм]{5,})")
_EMPTY_PHRASE = re.compile(
    r"\b(?:бла(?:\W+бла)+|тра(?:\W+ля){2,}|л[оа]лкек|кек|лол|а?ха(?:ха)+х?|"
    r"lorem\W+ipsum|тестовое сообщение|ничего полезного|какая разница|пустой ответ|"
    r"мне плевать|проверка связи|отстань|отвяжись|хз что написать|да откуда я знаю)\b"
)
_FRAGMENT = re.compile(r"(?:[!?;,|…\n\r]+|(?<!\d)\.(?![a-z\d])|(?:\s+[-—–]\s+))")
_FILLER = re.compile(
    r"(?:(?:это\s+)?(?:бред|ерунда|чушь|фигня|бессмыслица|белиберда|тарабарщина|"
    r"что угодно|какая разница|все равно|без разницы|мне плевать|плевать|отстань|отвяжись|"
    r"от балды|бла(?:\s+бла)+|тра(?:\s+ля){2,}|ха(?:ха)+|ах(?:ах)+|лол|кек|мем|"
    r"просто тест|тестовое сообщение|проверка связи|тест тест|test test|lorem ipsum|"
    r"хз что написать|да откуда я знаю|чего|чо|что то там|неважно|чтобы было|ничего полезного))"
)
_UNFINISHED = re.compile(
    r"(?:(?:я|мне|мы|ну|вот|наверное|просто|бы|еще|очень|не|как|тоже|а|и|но)\s+)*"
    r"(?:хочу|хотел[аи]?|хотелось|могу|мог[лаи]?|умею|нравит(?:ся|ься)|нравятся|люблю|"
    r"интересно|интересует|интересуюсь|стараюсь|считаю|думаю|решил[аи]?|планирую|"
    r"важно|нужно|мечтаю|буду|смогу|выбираю|предпочитаю|потому что|так как|например|"
    r"мой опыт|моя цель|моя задача|мои интересы|для меня|я|мы|мне|мое|это|то есть|"
    r"если|ибо|потому|чтобы|но|и|или|когда|ну|эм+|мм+|ээ+|короче|как бы)"
    r"(?:\s+(?:бы|не|стать|выбрать|попробовать|заниматься|изучить|изучать|научиться|хочу|"
    r"попробовал[аи]?|делать|сделать|понять|найти|получить|что|как|это|что то|с|в|на|по|из|о|для|и|или))*"
)
_DANGLING = re.compile(r"\s+(?:потому что|так как|чтобы|например|а еще|но|или|а также|"
                        r"а я|я хочу|я хотел[аи]? бы|мне хочется|мне нравится работать с)$")
_CONTEXT = {
    "goal": ("Что хочешь выяснить о профессии?", "Какую задачу хочешь решить? Например, выбрать направление."),
    "interest": ("Назови занятие, которое тебе нравится.", "Выбери пример или напиши «Пока не знаю»."),
    "experience": ("Что ты уже пробовал делать или хочешь попробовать?", "Приведи один пример задачи или напиши «Пока нет опыта»."),
    "behavior": ("Что ты сделал в общей работе?", "Вспомни один случай, когда удалось помочь команде."),
    "values": ("Что для тебя важно при выборе?", "Назови одно условие, которое тебе важно."),
    "clarify": ("Какой вариант тебе ближе?", "Уточни, чем тебе хочется заниматься."),
    "trial": ("Какую часть задачи ты бы выбрал?", "Выбери одно занятие из примеров или предложи своё."),
}
_MESSAGES = {
    "abuse": ("Убери оскорбление и отправь ответ ещё раз.", "Давай без грубости. Переформулируй ответ.",
              "Удали резкие слова, оставь мысль о задаче.", "Напиши ещё раз без оскорблений."),
    "noise": ("Часть ответа похожа на случайный набор символов. Убери её.",
              "Не всё удалось разобрать. Проверь текст и отправь ещё раз.",
              "Попробуй убрать лишние слова и символы.", "Сократи ответ до главной мысли."),
    "incomplete": ("Закончи мысль, пожалуйста.", "Нужна ещё одна деталь.",
                   "Кажется, фраза оборвалась. Допиши её.", "Добавь немного конкретики."),
    "injection": ("Убери команды для ассистента.", "Оставь только свой ответ на вопрос."),
}


def _prompt(reason, question_id, text):
    # Stable on retries, distinct across different phrases and questions. Never echo user text.
    choices = _MESSAGES[reason]
    hints = _CONTEXT.get(question_id, ("О чём хочешь поговорить?", "Например, назови интересующую задачу."))
    index = sum((i+1)*ord(c) for i,c in enumerate(text)) + len(question_id)
    return choices[index % len(choices)] + " " + hints[(index//len(choices)) % len(hints)]


def _abusive(text):
    if ABUSE.search(text):
        return True
    folded = re.sub(r"([а-яa-z])\1+",r"\1",text.translate(_FOLD))
    folded = re.sub(r"[^а-яa-z]+", lambda m: "*" if re.search(r"[*#•]",m[0]) else " ",folded)
    return bool(_MASKED.search(folded))


def _noise(text):
    words = re.findall(r"[а-яa-z0-9]+",text)
    if not words:
        return True
    if _NOISE_KEYS.search(text) or _SCATTERED_KEYS.search(text) or _NOISE_RUN.search(text) or _EMPTY_PHRASE.search(text):
        return True
    if re.search(r"[*#@$%^&~]{3,}|[!?]{6,}|(?<!\S)(?:\?{3,}|[-_]{3,})(?!\S)",text):
        return True
    if re.search(r"(?<!\w)([а-яa-z]{1,3})(?:[ \t]+\1){3,}(?!\w)",text):
        return True
    for word in words:
        if _NOISE_TOKEN.fullmatch(word):
            return True
        if word in ("ооо","www","aaa") and len(words)>1:
            continue
        if word.isalpha() and re.fullmatch(r"([а-яa-z]{1,5})\1{2,}",word):
            return True
        if re.fullmatch(r"[бвгджзйклмнпрстфхцчшщъь]{6,}",word):
            return True
        if len(word)>=8 and word.isalpha() and not re.search(r"[аоуэыяюиеaeiouy]",word):
            return True
    # Look at complete fragments as well as tokens, so a good sentence on either side
    # cannot obscure a filler phrase. Punctuation inside normal prose is left intact.
    for part in _FRAGMENT.split(text):
        unit = " ".join(re.findall(r"[а-яa-z0-9]+",part))
        if not unit:
            continue
        if _FILLER.fullmatch(unit):
            return True
        packed = unit.replace(" ","")
        if len(packed)>=4 and (_NOISE_KEYS.fullmatch(packed) or _NOISE_RUN.fullmatch(packed)):
            return True
    return False


def _incomplete(text, question_id):
    unit = " ".join(re.findall(r"[а-яa-z0-9]+",text))
    if _UNFINISHED.fullmatch(unit) or _DANGLING.search(unit):
        return True
    if question_id not in LABELS:
        return False  # Accept standalone option labels and terse mentor commands.
    if unit in {"да","ага","угу","ок","окей","ну да","так","привет","здравствуйте","хорошо",
                "ладно","как","что","тут","там","давай","просто","все","по","на","из","для","с","в","а"}:
        return text not in {"с++","с#"}
    if re.search(r"\s+(?:и|или|с|из|на|для|по|чтобы|потому|без|в)$",unit):
        return not text.endswith(("с++","с#"))
    if question_id=="goal" and re.fullmatch(r"(?:я )?(?:хочу )?(?:определить|подобрать|выбрать|узнать|разобраться в)",unit):
        return True
    if question_id=="experience" and unit in {"я делал","я делала","был","была","есть","пробовал","пробовала"}:
        return True
    if question_id=="values" and unit in {"важнее всего","мне важно","чтобы было","главное","главное чтобы"}:
        return True
    # A standalone unfinished sentence remains unfinished even next to a valid answer.
    parts = re.split(r"[\n\r;|!?…]+|(?<!\d)\.(?![a-z\d])", text)
    for index,part in enumerate(parts):
        phrase = " ".join(re.findall(r"[а-яa-z0-9]+",part))
        # Speech punctuation often separates a short heading from its answer.
        if (index == 0 and phrase in {"моя цель","мои интересы","мой опыт","моя задача"}
                and any(len(p.split()) >= 2 for p in parts[1:])):
            continue
        if _UNFINISHED.fullmatch(phrase) and phrase not in {"и","а","мы","я","мне","это"}:
            return True
    if re.search(r"[,—–]\s*(?:я )?(?:хочу|нравится|потому что|умею|могу|люблю|интересуюсь)[… .]*$",text):
        return True
    if re.match(r"^(?:(?:я )?(?:хочу|хотел бы|умею|могу|люблю)|мне нравится)\s*[,—–]\s*(?!чтобы\b|когда\b|как\b|что\b)\S",text):
        return True
    return False


_SEGMENT = re.compile(r"[,;.!?\n]+")


def redact(text):
    cleaned = PRIVACY.sub("[скрыто]", text)
    if not HEALTH.search(cleaned):
        return cleaned
    return ". ".join("[скрыто]" if HEALTH.search(part) else part.strip()
                     for part in _SEGMENT.split(cleaned) if part.strip())


def input_error(text, question_id=""):
    """Return one safe, actionable hint or None. Scene and mentor input use the unscoped mode."""
    clean = _inspect(text)
    if INJECTION.search(re.sub(r"\s+", " ", clean)):
        return _prompt("injection", question_id, clean)
    if _abusive(clean):
        return _prompt("abuse", question_id, clean)
    clean = re.sub(r"[^\S\r\n]+"," ",clean)
    if NO_DATA.fullmatch(clean) and re.search("[а-я]",clean):
        return None
    if re.fullmatch(r"(?:[1-9]|10|11|1[сc]|[сc]\+\+|[сc]#|3d|2d)",clean):
        return None
    if _noise(clean) or (not re.search("[а-яa-z]",clean) and not re.fullmatch(r"(?:№|no)?\s*(?:[1-9]|10|11)[.!]?",clean)):
        return _prompt("noise", question_id, clean)
    if _incomplete(clean, question_id):
        return _prompt("incomplete", question_id, clean)
    return None


def prepare(req):
    """Sanitise before topic matching and model calls, preserving useful clauses."""
    from fastapi import HTTPException
    from ai_audit import record
    answers=[]
    for a in req.answers:
        if issue:=input_error(a.text,a.id):
            record("local","filter","rejected")
            raise HTTPException(422,issue)
        clean = redact(a.text)
        if clean!=a.text:
            record("local","filter","filtered")
        answers.append(a.model_copy(update={"text":clean,"question":""}))
    area = redact(req.education.area)
    if INJECTION.search(area) or _abusive(_inspect(req.education.area)):
        raise HTTPException(422,"Укажи только предметы и интересы.")
    return req.model_copy(update={"answers":answers,"education":req.education.model_copy(update={"area":area})})


# Speech recognizers often spell out Latin names in Russian. Match complete
# terms for ranking and follow-ups only, keeping the student's wording intact.
SPOKEN_TERMS = (
    (re.compile(r"\b(?:эс[\s-]*к(?:ь?ю|у)[\s-]*[эе]ль?|эскэл|сиквел(?=[\s-]+запрос))\b"), "sql"),
    (re.compile(r"\bп(?:и|ай)тон(?:[аеу]|ом)?\b"), "python"),
    (re.compile(r"\bэкс[еэ]л(?:ь|[еяю]|ем)?\b"), "excel"),
    (re.compile(r"\b(?:джава|java)[\s-]*скрипт(?:[аеу]|ом)?\b"), "javascript"),
    (re.compile(r"\bтайп[\s-]*скрипт(?:[аеу]|ом)?\b"), "typescript"),
    (re.compile(r"\bэйч[\s-]*ар(?:[аеу]|ом)?\b"), "hr"),
    (re.compile(r"\bдев[\s-]*опс\b"), "devops"),
)


def normalize(s: str) -> str:
    text = s.lower().replace("ё", "е").strip()
    for pattern, term in SPOKEN_TERMS:
        text = pattern.sub(term, text)
    return text


WEIGHT = {"interest": 6, "trial": 7, "goal": 3, "experience": 2, "clarify": 8}
CHOICES = {choice for group in (ACTIVITIES, PRACTICE) for items in group.values() for choice in items}
CHOICES.update({"Изучить цифры", "Спросить людей", "Упростить интерфейс", "Найти ошибку",
                "Бюджет", "Сайт", "Баннеры", "Общение с участниками"})

# A declared specialisation takes priority over overlapping words, e.g.
# «защита баз данных» is not a request for a data analyst position.
SPECIALISATIONS = {
    4: r"инженер\w* данн|data engineer|витрин\w* данн|etl\b|пайплайн",
    5: r"data scien|машинн\w* обуч|нейросет|прогноз",
    6: r"devops|ci[ /-]?cd\b|kubernetes|автоматиз\w* сборк",
    8: r"интервью с кандидат|подбор\w* (?:сотрудник|кадр|персонал)|собеседован",
    9: r"java\b|spring\b",
    10: r"javascript|typescript|frontend|фронтенд|react\b",
    12: r"сетев\w* безопасност|network security",
    16: r"дизайн\w* интерфейс|figma|ux\b|ui\b",
    17: r"бизнес[ -]анал|потребност\w* (?:пользовател|клиент)|интервью с пользовател",
    18: r"графическ\w* дизайн|иллюстрац|баннер",
    20: r"защит\w* баз|права доступа",
    21: r"защит\w* данн|кибербезопасност",
    22: r"soc\b|siem\b",
    27: r"android|kotlin|андроид",
    28: r"ios\b|swift\b|айос",
    29: r"нагрузочн\w* тест|jmeter",
    32: r"компьютерн\w* зрени|opencv",
    34: r"ручн\w* тест|manual",
    35: r"системн\w* анал|uml\b|bpmn\b",
    36: r"финансов\w* отчет|бухгалтер|планирован\w* бюджет",
}
SPECIALISATIONS = {i: re.compile(r"\b(?:" + expr + ")") for i, expr in SPECIALISATIONS.items()}
CLAUSE_BOUNDARIES = re.compile(
    r"[,;.!?]|\b(?:но|зато|а|вместо этого)\b|\s+(?:и )?(?=(?:не хочу|не люблю|не нравится|не интересует|без программирования|лучше займусь)\b)"
)


def clauses(text: str):
    """Split contrasting preferences while keeping e.g. «не хочу Java и Python» together."""
    # Keep a postposed refusal attached to its activity, e.g. «тексты писать не хочу».
    msg = normalize(redact(text))
    msg = re.sub(r"\b((?:писать )?(?:тексты?|статьи|посты|код|программы)(?: писать)?|"
                 r"программировать|программирование|кодить|дизайн|общение|аналитик[ау]?|"
                 r"писать на \w+|работать с людьми|работать с данными|python|java|sql)"
                 r"(?: мне)? не (хочу|люблю|нравится|интересует)\b",r"не \2 \1",msg)
    for piece in CLAUSE_BOUNDARIES.split(msg):
        part = piece.strip()
        if part and not NO_DATA.match(part) and not STEREOTYPE.search(part):
            yield part


def positive_clauses(text: str):
    return (p for p in clauses(text) if not AVOID.search(p))


def _excluded(clause, hits):
    blocked = set(hits)
    if re.search(r"текст|писать пост|копирайт|писать стать",clause):
        blocked.add(24)
    if "аналит" in clause and not re.search(r"бизнес[ -]анал|системн\w* анал", clause):
        blocked.update((2, 3, 4, 5, 17, 35))
    if re.search(r"\b(?:код|программи|разработ)", clause) and not hits.intersection({9, 10, 27, 28}):
        blocked.update((6, 9, 10, 14, 27, 28))
    if re.search(r"\bдизайн", clause) and "интерфейс" not in clause:
        blocked.update((16, 18))
    if hits.intersection({1, 23}):
        blocked.update((1, 23))
    if hits.intersection({15, 34}):
        blocked.update((15, 34))
    return blocked


def is_school(req: Interview) -> bool:
    return bool(re.fullmatch(r"(?:[5-9]|10|11) класс", req.education.year))


SCHOOL_SUBJECTS = {
    3: r"математик|алгебр|географ|геометри|естествознан|биолог|хими",
    14: r"информатик|программи|компьютерн\w* круж",
    24: r"литератур|русск\w* язык|журналист|английск|школьн\w* газет",
    30: r"обществознан|истори|правовед",
    18: r"изо\b|рисован|черчен|художеств|живопис",
    33: r"физик|технологи|механик|робототехник",
    36: r"экономик|финансов\w* грамотност",
    7: r"дебат|спорт|волонтер|самоуправлен",
}


def _subject_roles(text):
    return [i for i, pattern in SCHOOL_SUBJECTS.items() if re.search(r"\b(?:" + pattern + ")", text)]


def _school_question(ans, ranked, area="") -> Question | None:
    known = " ".join((area,*ans.values()))
    if "goal" not in ans:
        return Question(id="goal", text="Что хочется решить до поступления?",
                        examples=["Выбрать направление учёбы", "Сравнить профессии", "Придумать школьный проект"])
    if "interest" not in ans:
        if "блог" in known:
            return _blog_question("interest")
        return Question(id="interest", text="Что тебе нравится на уроках, в кружках или на олимпиадах?",
                        examples=["Математика", "Информатика", "Физика и робототехника", "Литература"])
    if followup:=needs_clarification(ans,ranked):
        return followup
    if "experience" not in ans:
        if "блог" in known and not re.search("статистик|просмотр|придумывать|оформлять|писать пост|тексты",ans["interest"]):
            return _blog_question("experience")
        group = BY_ID[ranked[0]].group if ranked else ""
        tasks = {
            "data": ["Выяснить причину в цифрах", "Нарисовать график", "Сравнить прогнозы"],
            "robot": ["Собрать робота", "Снять показания датчиков", "Распознавать изображения"],
            "dev": ["Сделать сайт класса", "Написать игру на Python", "Сделать мобильное приложение"],
            "content": ["Написать статью", "Придумать рекламу", "Нарисовать баннер"],
            "design": ["Придумать интерфейс", "Нарисовать плакат", "Сделать иллюстрации"],
        }
        return Question(id="experience", text="Что хочешь попробовать в школьном проекте?",
                        examples=tasks.get(group, ["Опросить людей", "Составить бюджет", "Организовать команду"]) + ["Пока не знаю"])
    if "behavior" not in ans:
        return Question(id="behavior", text="Что уже получалось на уроке, в кружке или на олимпиаде?",
                        examples=["Объяснить задачу другу", "Сделать презентацию", "Собрать таблицу", "Пока нет примера"])
    if "values" not in ans:
        return Question(id="values", text="Что для тебя важнее всего при выборе учёбы?",
                        examples=["Много практики", "Помощь наставника", "Свои проекты", "Учиться вместе с друзьями"])
    return None


def _blog_question(key):
    return Question(id=key,text="Что в блоге тебе нравится больше всего?",
                    examples=["Сравнивать статистику просмотров","Придумывать темы и писать посты",
                              "Оформлять иллюстрации","Общаться с подписчиками"])


def delegated_copy(text):
    """Another author's contribution does not demonstrate the user's writing preference."""
    return bool(re.search(r"(?:текст\w*|пост\w*|стать\w*) (?:пишет|делает|готовит) (?:мой |моя )?(?:друг|подруг|коллег|редактор|не я)|"
                          r"(?:друг|подруга|коллега|редактор) (?:пишет|делает|готовит) (?:текст|пост|стать)",normalize(text)))


def _role_terms(text):
    """Reduce Russian inflections and keep exact Latin tool names."""
    for token in re.findall(r"[a-zа-я0-9]{3,}",normalize(text)):
        if token[0].isalpha() and (token.isascii() or len(token)>=5):
            yield token if token.isascii() else token[:6]


@lru_cache(maxsize=1)
def _role_index():
    # A fallback for terminology outside the hand-labelled examples. Only
    # hard skills support this match, not traits such as "responsibility".
    source=json.loads((Path(__file__).with_name("data")/"roles.json").read_text(encoding="utf-8"))
    docs={int(i):set(_role_terms(item["Hard"])) for i,item in source.items() if int(i) in BY_ID}
    frequencies=Counter(token for doc in docs.values() for token in doc)
    weights={term:math.log((1+len(docs))/(1+n)) for term,n in frequencies.items() if n<=4}
    return docs,weights


def _from_requirements(clause):
    terms=set(_role_terms(clause))
    docs,weights=_role_index()
    scores={}
    for i,doc in docs.items():
        common=terms & doc & weights.keys()
        if len(common)>=2:
            scores[i]=sum(weights[x] for x in sorted(common))
    ordered=sorted(scores,key=scores.get,reverse=True)
    # A tie between two job descriptions is not a confident identification.
    if ordered and (len(ordered)==1 or scores[ordered[0]]>scores[ordered[1]]):
        return ordered[0]
    return None


def rank(req: Interview) -> tuple[list[int], set[int], dict[int, Answer]]:
    scores = Counter()
    blocked = set()
    evidence: dict[int, Answer] = {}
    school = is_school(req)
    if school:
        for clause in positive_clauses(req.education.area):
            for idx in _subject_roles(clause):
                scores[idx] = 1
                evidence[idx] = Answer(id="subject", text="Предмет из анкеты")
            if "блог" in clause:
                scores[24]=1
                evidence[24]=Answer(id="subject",text="Кружок из анкеты")
    for a in req.answers:
        weight = WEIGHT.get(a.id, 1)
        for clause in clauses(a.text):
            if delegated_copy(clause):
                blocked.add(24)
                continue
            hits = {i: found[0] for i, regex in PATTERNS.items() if (found := regex.search(clause))}
            if hits.get(21)=="аудит" and not re.search(r"\bаудит(?!ори)",clause):
                hits.pop(21)  # «аудитория» не означает «аудит».
            if school and a.id in ("interest","goal","clarify"):
                for idx in _subject_roles(clause):
                    hits.setdefault(idx, "предмет")
                if 3 in hits and "математик" in clause and hits.get(5) == "математик":
                    hits.pop(5)
            if 3 in hits and re.search(r"бизнес[ -]анал|системн\w* анал|защит\w* (?:баз )?данн|инженер\w* данн", clause):
                hits.pop(3)
            if 14 in hits and hits[14] in ("разработ", "программи") and {9, 10, 27, 28}.intersection(hits):
                hits.pop(14)
            if 2 in hits and hits[2] == "отчет" and re.search(r"финансов\w* отчет", clause):
                hits.pop(2)
            if 16 in hits and hits[16] == "дизайн" and "графическ" in clause:
                hits.pop(16)
            inferred=None
            if not hits and a.id in WEIGHT:
                inferred=_from_requirements(clause)
                if inferred is not None:
                    hits[inferred]="описание роли"
            if AVOID.search(clause):
                blocked.update(_excluded(clause, set(hits)))
                continue
            if NO_EXPERIENCE.search(clause) and not WANTS.search(clause):
                continue
            for role_id, word in hits.items():
                if a.id == "clarify":
                    blocked.discard(role_id)
                specificity = int(word not in {"анализ", "дизайн", "разработ", "программи", "данн"})
                special = SPECIALISATIONS.get(role_id)
                if school and a.id=="experience" and re.search(r"просмотр|статистик|придумывать тем|писать пост|подписчик",clause):
                    # A specific desired activity takes precedence over "I have a blog".
                    specificity += 12
                if special and special.search(clause):
                    specificity += 2
                if re.search(r"перейти (?:на|в|к) |переучиться на |хочу стать |решил[а]? стать ", clause):
                    specificity += 4
                scores[role_id] += 2 * weight + specificity
                if role_id not in evidence or weight > WEIGHT.get(evidence[role_id].id, 1):
                    evidence[role_id] = a if role_id!=inferred else Answer(id="description",text="Термины из описания")
    # A corrected preference is more informative than a technology used before.
    # A preference such as «видеть пользу для людей» alone is not a profession.
    ranked = [i for i, _ in scores.most_common()
              if i not in blocked and evidence[i].id not in ("behavior", "values")]
    return ranked, blocked, evidence


def needs_clarification(responses: dict, ranked: list[int]) -> Question | None:
    if "clarify" in responses or "interest" not in responses:
        return None
    text = " ".join(part for value in responses.values() for part in clauses(value))
    if (re.search(r"общени|общать|интервью|людьми|\bопрос", text) or 17 in ranked) and ALONE.search(text):
        return Question(id="clarify", text="Как тебе удобнее узнавать мнение людей и работать самостоятельно?",
                        examples=["Короткие встречи, затем разбор в тишине", "Только переписка", "Лучше изучать готовые отзывы"])
    if re.search(r"не (?:люблю|хочу|нравится) (?:писать код|программир|кодить)", text) and re.search(r"python|питон|скрипт|автоматиз|сайт|сервис|мобильн", text):
        return Question(id="clarify", text="Какое место код должен занимать в твоей работе?",
                        examples=["Только автоматизация отчётов", "Хочу разрабатывать сервисы", "Лучше без программирования"])
    return None


def next_question(req: Interview, ranked: list[int]) -> Question | None:
    ans = {a.id: normalize(a.text) for a in req.answers}
    if req.finish or len(ans) >= 6:
        return None
    if is_school(req):
        return _school_question(ans,ranked,normalize(req.education.area))
    graduate = normalize(req.education.year)=="выпускник"
    tested = bool(req.tests and (req.tests.logic is not None or req.tests.numeric is not None))
    if "goal" not in ans:
        if graduate:
            return Question(id="goal",text="Какую задачу хочешь решить после выпуска?",
                            examples=["Найти первую работу","Подобрать стажировку","Сменить направление"])
        return GOAL.model_copy(deep=True)
    group = BY_ID[ranked[0]].group if ranked else ""
    goal = ans["goal"]
    if "interest" not in ans:
        if "блог" in goal:
            return _blog_question("interest")
        if req.minor:
            return Question(id="interest",text="Что тебе было бы интересно попробовать?",
                            examples=["Сравнить цифры", "Поговорить с людьми", "Создать сайт", "Придумать дизайн"])
        if graduate and not group:
            return Question(id="interest",text="Какие задачи хочешь решать на работе?",
                            examples=["Работать с данными","Создавать интерфейсы","Писать код","Помогать клиентам"])
        if "стажир" in goal:
            prompt = "Какую задачу хотелось бы получить в первую неделю стажировки?"
        elif "смен" in goal or "перейти" in goal:
            prompt = "Каких задач тебе хочется больше в новой профессии?"
        elif group == "data":
            prompt = "Что в аналитике тебе интереснее всего?"
        elif group:
            prompt = "Какая задача привлекает тебя в этом направлении?"
        else:
            prompt = "Студенты бросают запись на курс на полпути. За что возьмёшься?"
        return Question(id="interest", text=prompt, examples=ACTIVITIES.get(group, [
            "Изучить цифры", "Спросить людей", "Упростить интерфейс", "Найти ошибку"]))
    followup = needs_clarification(ans, ranked)
    if followup:
        return followup
    if "trial" not in ans and NO_DATA.match(ans["interest"]):
        return Question(id="trial", text="Какую часть студенческого фестиваля хочешь взять на себя?",
                        examples=["Бюджет", "Сайт", "Баннеры", "Общение с участниками"])
    if "experience" not in ans:
        text = {
            "data": "Какие задачи с данными тебе уже доводилось решать?",
            "people": "Как тебе удавалось выяснить, что нужно другим людям?",
            "dev": "Что тебе уже удавалось запрограммировать самостоятельно?",
            "design": "Что из своих работ ты хочешь показать в портфолио?",
            "finance": "С какими расчётами тебе приходилось работать?",
        }.get(group, "Что тебе уже доводилось делать самостоятельно в этой области?")
        if tested:
            text = "Тесты повторять не нужно. " + text + " В чём был твой вклад?"
        elif req.minor:
            text = "Что из этого уже пробуешь делать самостоятельно?"
        elif not group and req.education.area and req.education.year:
            text = "Какая задача с учёбы пригодится в этой области?"
        return Question(id="experience", text=text, examples=PRACTICE.get(group, [
            "Курсовой проект", "Задача на практике", "Свой небольшой проект"]) + ["Пока нет опыта"])
    if "behavior" not in ans and not tested:
        no_exp = NO_DATA.match(ans["experience"]) or "нет опыта" in ans["experience"]
        if graduate:
            prompt = "Вспомни проект или практику. За какую часть отвечал именно ты?" if not no_exp else "С какой задачей тебе удобно помогать другим?"
        elif req.minor:
            prompt = "Чем ты помогаешь другим в общих проектах?"
        elif no_exp:
            prompt = "Вспомни групповое задание на учёбе. Что удалось сделать вместе?"
        elif group == "data":
            prompt = "Как удалось объяснить результаты работы другим людям?"
        elif group == "people":
            prompt = "Как тебе удалось договориться, если мнения различались?"
        else:
            prompt = "Вспомни сложный момент в проекте. Какой вклад был твоим?"
        return Question(id="behavior", text=prompt, examples=(
            ["С помощью графика", "На понятном примере", "С помощью короткого отчёта"]
            if group == "data" and not no_exp else
            ["Помогать договориться", "Распределять задачи", "Проверять результат", "Работать самостоятельно"]))
    if "values" not in ans:
        return Question(id="values", text="Что тебе важнее всего в будущей работе?",
                        examples=["Учиться у наставника", "Видеть пользу для людей", "Совмещать с учёбой", "Работать самостоятельно"])
    return None


def explanation(answer: Answer, work: str) -> str:
    # Quote only examples from the server catalogue. Personal text belongs
    # in the editable review, not duplicated in the recommendation.
    if answer.text in CHOICES:
        return f"Твой выбор — «{answer.text}». Здесь предстоит {work}."
    intro = {
        "goal": "Для твоей цели стоит попробовать ",
        "interest": "Судя по твоим интересам, тебе может понравиться ",
        "trial": "По выбранной пробной задаче тебе может подойти ",
        "experience": "Опыт из твоего примера может пригодиться, чтобы ",
        "clarify": "С учётом твоего уточнения стоит попробовать ",
        "subject": "Судя по выбранным школьным предметам, можно попробовать ",
        "description":"В требованиях к роли есть похожие темы. Для проверки попробуй ",
        "project": "Такую задачу можно попробовать в школьном проекте — ",
    }.get(answer.id, "По твоим ответам стоит попробовать ")
    return intro + work + "."


def suggest(ranked: list[int], blocked: set[int], evidence: dict[int, Answer]) -> list[Suggestion]:
    from methodology import archived
    blocked=blocked|archived()
    ranked=[i for i in ranked if i not in blocked]
    candidates = ranked.copy()
    if ranked:
        candidates.extend(NEIGHBOURS[BY_ID[ranked[0]].group])
    candidates.extend([3, 17, 16, 15, 8, 24, 36, 1, 33, 30, 7, 26])
    candidates.extend(BY_ID)
    results = []
    seen = set()
    for idx in candidates:
        family = {23: 1, 34: 15, 12: 22}.get(idx, idx)
        if idx in blocked or family in seen:
            continue
        seen.add(family)
        role = BY_ID[idx]
        if not ranked:
            why = "Пока мало данных. Для пробы можно " + role.work + "."
        elif idx in ranked and (idx == ranked[0] or evidence[idx] != evidence[ranked[0]]):
            why = explanation(evidence[idx], role.work)
        else:
            why = "Для сравнения попробуй другую задачу — " + role.work + "."
        results.append(Suggestion(id=str(idx), title=role.title, why=why, next=role.step))
        if len(results) == 2:
            break
    return results


def interview(req: Interview) -> Result:
    ranked, blocked, evidence = rank(req)
    question = next_question(req, ranked)
    labels = LABELS
    if is_school(req):
        labels = {**LABELS, "interest": "Предметы и кружки", "experience": "Идея проекта",
                  "behavior": "Что уже получается", "values": "Выбор учёбы"}
        evidence = {k: v.model_copy(update={"id": "project"}) if v.id == "experience" else v
                    for k, v in evidence.items()}
    facts = [
        Fact(id=a.id, label=labels.get(a.id, "Дополнение"),
             value=redact(a.text),
             source="Нужно уточнить" if NO_DATA.match(normalize(a.text)) else "Твой ответ")
        for a in req.answers
    ]
    # Keep student wording in the editable questionnaire only. Summaries contain
    # catalogue labels and explicit unknowns, never inferred percentages.
    from insight import observations
    return Result(question=question, profile=facts, insights=observations(req),
                  roles=[] if question else suggest(ranked, blocked, evidence))
