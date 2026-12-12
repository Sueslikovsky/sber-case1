"""Optional question phrasing. Only server-owned strings enter a prompt."""

import asyncio
import json
import os
import re
import ssl
import time
import uuid

import httpx
import economy

from catalogue import BY_ID
from interview import Interview, Question, rank, HEALTH, ABUSE, INJECTION, PRIVACY
from ai_audit import record

OAUTH = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
CHAT = "https://api.giga.chat/v1/chat/completions"
SYSTEM = (
    "Ты карьерный консультант для студентов. Переформулируй данный вопрос, "
    "сохрани его тему и совместимость со всеми примерами ответа. "
    "Учитывай направление как гипотезу. Не утверждай, что у человека уже есть навык. "
    "Обращайся на ты, используй гендерно-нейтральную формулировку. "
    "Верни только один вопрос на русском языке до 145 символов. "
    "Без разметки, ссылок, личных данных, выдуманных фактов и вакансий."
)
FORBIDDEN = re.compile(
    r"паспорт|возраст|национальност|религи|фамили|имя\b|телефон|мужчин|женщин|"
    r"инвалид|\bпол\b|гражданств|регистрац|адрес|почт[уы]|девуш|парн|мальчик|девочк|раса|семейное полож|https?|www|@|[\d<>#*]",
    re.I,
)

MENTOR_SYSTEM = (
    "Ты карьерный наставник. В JSON переданы проверенные данные карты и смысл беседы. "
    "Ответь по-русски на текущий вопрос с учётом прошлых тем и выбранной роли. "
    "Дай конкретное действие и пример по задаче роли. Если просят пример, напиши сам пример. "
    "Заверши коротким встречным вопросом, если он поможет продолжить разговор. "
    "Отвечай на ты, без домыслов об опыте, работодателях и пользователе. "
    "Материалы уже показаны отдельно. Не называй ресурсы, организации, события, вакансии, "
    "зарплаты или сроки. Никаких ссылок, контактов и обещаний трудоустройства. "
    "Не говори, что поменял карту или отправил заявку. Только простой текст, до 360 знаков."
)
_UNSUPPORTED = re.compile(
    r"паспорт|возраст|национальност|религи|фамили|телефон|мужчин|женщин|"
    r"\bпол\b|гражданств|регистрац|адрес|почт[уы]|девуш|парн|мальчик|девочк|раса|"
    r"https?|www|@|[<>#*{}\[\]\\/₽$%]|[\w-]+\.[a-zа-я]{2,}\b|\d{3,}|"
    r"гарантир|точно возьмут|тебя примут|обязательно приглас|приглашение отправ|"
    r"я (?:уже )?(?:отправ|зарегистр|записал|изменил|поменял|подал)|"
    r"зарплат|рубл|тысяч|ваканси[ияю]\s+(?:в|открыт)|работодател\w* (?:обязан|требу)|"
    r"\b(?:курс\w*|вебинар\w*|сайт\w*|сбер\w*|яндекс\w*|google|hh|телеграм|регистраци\w*)\b",re.I)


def mentor_prompt(context):
    return json.dumps(context, ensure_ascii=False, separators=(",",":"))


def valid_mentor_reply(text, context):
    if not isinstance(text,str) or not 30<=len(text)<=520 or not re.search("[а-я]{3}",text,re.I):
        return False
    if any(pattern.search(text) for pattern in (_UNSUPPORTED,HEALTH,ABUSE,INJECTION,PRIVACY)):
        return False
    # A portfolio task alone doesn't explain how to obtain an interview.
    if context["вопрос"].startswith("Как получить приглашение") and "Уточнение." not in context["вопрос"]:
        if not re.search(r"отклик|откликн|резюме|рекрутер|сопроводител|портфолио|отправь|напиши",text,re.I):
            return False
    # Do not accept a generic greeting or an unrelated answer. Require at least
    # one meaningful stem from the role, its task or the current topic.
    def stems(value):
        return {word[:5] for word in re.findall("[а-яa-z]{5,}",value.casefold())
                if word[:5] not in {"какой","какие","ответ","нужно","можно","чтобы","расск","подго","опиши","сдела","приме","хочеш","выбор"}}
    anchors=" ".join([context["роль"],context["задача"],context["вопрос"],*context["навыки"]])
    return bool(stems(anchors)&stems(text))


class GigaChat:
    def __init__(self):
        self.credentials = re.sub(r"^Basic\s+", "", os.getenv("GIGACHAT_CREDENTIALS", "").strip(), flags=re.I)
        self.access_token = re.sub(r"^Bearer\s+", "", os.getenv("GIGACHAT_ACCESS_TOKEN", "").strip(), flags=re.I)
        self.status = "pending" if self.credentials or self.access_token else "disabled"
        self.token = ""
        self.expiry = 0.0
        self.lock = asyncio.Lock()

    @property
    def mode(self) -> str:
        return "gigachat" if self.credentials or self.access_token else "local"

    async def authorize(self, client: httpx.AsyncClient) -> str:
        if not self.credentials:
            if self.access_token:
                return self.access_token
            raise ValueError("Нет ключа GigaChat")
        async with self.lock:
            if self.token and time.time() + 60 < self.expiry:
                return self.token
            response = await client.post(
                OAUTH, data={"scope": os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")},
                headers={"Authorization": "Basic " + self.credentials, "RqUID": str(uuid.uuid4()),
                         "Accept": "application/json"},
            )
            response.raise_for_status()
            payload = response.json()
            self.expiry = int(payload["expires_at"])
            if self.expiry > 10**11:
                self.expiry /= 1000
            self.token = str(payload["access_token"])
            return self.token

    async def rewrite(self, req: Interview, q: Question) -> str | None:
        candidates, _, _ = rank(req)
        # Neither free text, answers, profile fields nor test scores leave the app.
        subject = BY_ID[candidates[0]].title if candidates else "Выбор профессии"
        prompt = economy.question_prompt(subject,q)
        def acceptable(text):
            return (isinstance(text,str) and 12 <= len(text) <= 145 and text.endswith("?")
                    and text.count("?") == 1 and not any(
                        pattern.search(text) for pattern in (FORBIDDEN,HEALTH,ABUSE,INJECTION,PRIVACY)))
        try:
            text = await economy.cached(economy.cache_key("question",SYSTEM,prompt),
                                        lambda: self.complete(SYSTEM,prompt),acceptable)
        except asyncio.CancelledError:
            record("gigachat","question","timeout")
            raise
        if text:
            record("gigachat","question","used")
            return text
        record("gigachat","question","unsafe" if text else "fallback")
        return None

    async def complete(self, system: str, prompt: str) -> str | None:
        output = 340 if system==MENTOR_SYSTEM else 100
        async with economy.Charge(system+prompt,output,cloud=True) as bill:
            if bill is None:
                return None
            answer = await self._generate(system,prompt,output,bill)
            if answer is None:
                bill.failed()
            return answer

    async def _generate(self, system, prompt, output, bill):
        try:
            tls = ssl.create_default_context()
            if ca := os.getenv("GIGACHAT_CA_BUNDLE"):
                tls.load_verify_locations(cafile=ca)
            async with httpx.AsyncClient(verify=tls, timeout=5.0, trust_env=False) as client:
                token = await self.authorize(client)
                bill.dispatched = True
                response = await client.post(
                    CHAT, headers={"Authorization": "Bearer " + token},
                    json={"model": os.getenv("GIGACHAT_MODEL", "GigaChat"),
                          "messages": [{"role": "system", "content": system},
                                       {"role": "user", "content": prompt}],
                          "max_tokens": output, "temperature": 0.3},
                )
                if 400 <= response.status_code < 500:
                    bill.dispatched = False
                if response.status_code == 401:
                    self.expiry = 0
                response.raise_for_status()
                self.status = "ok"
                payload = response.json()
                bill.usage(payload)
                choice = payload["choices"][0]
                if not isinstance(choice, dict) or choice.get("finish_reason") != "stop":
                    return None
                text = choice["message"]["content"]
                if not isinstance(text, str):
                    return None
                text = text.strip().strip("«»\"")
                return text
        except httpx.HTTPStatusError as exc:
            self.status = {400:"bad_request",401:"unauthorized",403:"forbidden",429:"rate_limit"}.get(
                exc.response.status_code, "unavailable")
            return None
        except asyncio.CancelledError:
            self.status = "timeout"
            raise
        except (httpx.HTTPError, OSError, KeyError, ValueError, IndexError, TypeError):
            # Do not log prompts, API errors containing payloads or credentials.
            self.status = "unavailable"
            return None
