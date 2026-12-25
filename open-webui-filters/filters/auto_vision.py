"""
title: Картинки
version: 2.8
description: Текст с картинок читает быстрая Omni, всё остальное про фото отвечает Qwen4. Если Omni недоступна, тоже Qwen4.
"""

import asyncio, re, time
import httpx
from pydantic import BaseModel
from open_webui.models.config import Config

ALL = re.compile(
    r"\b(перепиши|перепечатай|прочитай|прочти|прочесть|зачитай|распознай|расшифруй|извлеки|скопируй|выпиши|оцифруй|ocr)\b|\b(что|чего)\b.{0,25}\b(написан|напечатан|пишут)|как(ой|ая) (тут |здесь |там )?(текст|надпись)|что за (текст|надпись)|\bтекст\w* (с|со|на|из) (карти|фото|скрин|снимк)",
    re.I,
)
ONE = re.compile(
    r"как(ая|ую|ой|ие) (тут |здесь |там )?(сумм|дат|номер|адрес|телефон|код|срок|итог)|сколько к оплате|\bитог(о|ом)?\b|до какого числа",
    re.I,
)
HARD = re.compile(
    r"\b(переведи|перевод|посчитай|подсчитай|сложи|проверь|сравни|реши|объясни|разбери|проанализируй|что (это )?(значит|означает)|подумай|подробн\w*|найди ошибк\w*|что не так|что делать|спроси (умную|квен\w*|qwen\w*))\b|\b(что|чего)\b.{0,20}\b(купил|куплен|заказал|заказан|приобр|оплатил|заплатил)",
    re.I,
)
SIGN = re.compile(r"\b(вывеск|табличк|надпис|указател)", re.I)
READ = "\n\n(Перепиши текст с картинки целиком, буквы как на картинке.)"
PLACE = re.compile(
    r"\b(здани|постройк|крепост|церк|собор|храм|мечет|башн|памятник|монумент|площад|улиц|город|достопримечат|музе)|\b(двор(ец|ца|це)|дом|мост(а|у|ом|е)?|стату[яеию]|стран[аеуы])\b|(что|какое) (это |тут |здесь )?(за )?мест|\bгде (это|оно|он|она|мы|я)? ?(\?|$|находит|сделан|снят|снима)",
    re.I,
)
# дикие грибы, ягоды и растения: по фото модель путает ядовитое со съедобным, поэтому на них отвечает отдельная осторожная настройка
WILD = re.compile(
    r"\bгриб(ы|а|ов|у|ом|е|ами|ах|ок|очек|ница|ницу)?\b|\bягод(а|ы|у|е|ой|ка|ку|ки|ок|ами)?\b|съедобн|ядовит|\b(опята|опят|опёнок|опенок|лисички|лисичек)\b|\b(поганк|мухомор|сыроеж|подосин|подберез|подберёз|боровик|волнушк|груздь|грузди|маслят|моховик|свинушк|сморч)",
    re.I,
)
DISH = re.compile(
    r"\b(блюд|суп|пирог|рецепт|салат|паст[аыу]\b|соус|пицц|жарен|варен|варён|марин|солен|солён|банк|упаков|этикет|сколько|цен[аыу]\b|сто(ит|ят)\b)",
    re.I,
)
EAT = re.compile(r"\b(есть|съесть|кушать|пробовать|варить|жарить|сушить|солить|собирать|съел|поел|наел|отрав|тошн|плохо)", re.I)
SICK = re.compile(r"\b(съел|поел|наел|проглот|отрав|тошн|рвот|рвёт|рвет|плохо\b|болит)", re.I)
NOT_EAT = "Есть нельзя: по фото я могу спутать ядовитое со съедобным. "
CALL = "Звони 112: при отравлении ждать опасно. "
BRIEF = "Коротко: до 90 слов, без заголовков. "
SURE = "Если не уверен, что на картинке, так и скажи. Если на фото здание, город или памятник, название пиши, только если оно видно в надписи или это одно из самых известных мест мира, иначе скажи «Точно не узнал» и опиши, что видно: такие места ты часто путаешь. Гриб, ягоду или дикое растение никогда не называй съедобным."
WHERE = (
    "Ты часто путаешь здания, города и страны на фото, поэтому название пиши, только если оно видно в надписи на фото или это одно из самых известных мест мира. "
    "Иначе начни словами «Точно не узнал» и опиши, что видно: цвет, стиль, надписи. Догадку про место можно дать одной фразой со словом «возможно»."
)
LOCAL = " Местные здания, которые можно называть, если приметы совпали: "


class Filter:
    class Valves(BaseModel):
        priority: int = 20
        read_model: str = "omni-home"
        read_base: str = "omni"
        port: int = 8081
        smart_model: str = "qwen4-home"
        wild_model: str = "qwen4-wild"
        follow_up_turns: int = 1
        photo_turns: int = 4
        back_after: int = 60
        back_model: str = "lfm3"
        landmarks: str = ""  # местные здания и их приметы, например: «Старая ратуша (красный кирпич, часы на башне)»

    def __init__(self):
        self.valves = self.Valves()
        self.seen = (0.0, False)
        self.back = None

    @staticmethod
    def _has(m):
        c = m.get("content")
        return isinstance(c, list) and any(p.get("type") == "image_url" for p in c)

    @staticmethod
    def _text(m):
        c = m.get("content")
        return " ".join(p.get("text", "") for p in c if p.get("type") == "text") if isinstance(c, list) else c or ""

    @staticmethod
    def _add(m, s):
        c = m.get("content")
        m["content"] = c + [{"type": "text", "text": s}] if isinstance(c, list) else (c or "") + s

    async def _link(self):
        v = await Config.get_many("openai.api_base_urls", "openai.api_keys")
        keys = v.get("openai.api_keys") or []
        for i, u in enumerate(v.get("openai.api_base_urls") or []):
            if ":%d" % self.valves.port in u:
                return u.rstrip("/"), {"Authorization": "Bearer " + (keys[i] if i < len(keys) else "")}
        raise LookupError("нет подключения %d" % self.valves.port)

    async def _ready(self):
        "есть ли Omni на сервере быстрых моделей; ответ помним минуту"
        if not self.valves.read_model:
            return False
        if time.time() - self.seen[0] > 60:
            try:
                u, h = await self._link()
                async with httpx.AsyncClient(timeout=3) as c:
                    r = await c.get(u + "/models", headers=h)
                    r.raise_for_status()
                self.seen = (time.time(), any(m.get("id") == self.valves.read_base for m in r.json().get("data", [])))
            except Exception:
                return False
        return self.seen[1]

    async def _return(self):
        "после чтения вернуть на видеокарту LFM3, чтобы следующий обычный вопрос не ждал"
        try:
            await asyncio.sleep(self.valves.back_after)
            u, h = await self._link()
            async with httpx.AsyncClient(timeout=30) as c:
                await c.post(
                    u + "/chat/completions",
                    headers=h,
                    json={"model": self.valves.back_model, "messages": [{"role": "user", "content": "."}], "max_tokens": 1},
                )
        except Exception:
            pass

    async def inlet(self, body: dict, __metadata__: dict = None, __event_emitter__=None) -> dict:
        meta = __metadata__ or {}
        if str(body.get("model", "")).startswith("qwen4"):
            return body
        msgs = body.get("messages") or []
        users = [m for m in msgs if m.get("role") == "user"]
        if not any(self._has(m) for m in msgs):
            return body
        far = {"skip": 0, "ask": self.valves.photo_turns}.get(meta.get("home_image"), self.valves.follow_up_turns)
        recent = users[-1 - far :] if far else users[-1:]
        if not meta.get("task") and any(self._has(m) for m in recent):
            q = self._text(users[-1]).split("\n\n[ЗАМЕТКИ")[0]
            whole = bool(ALL.search(q))
            sign = whole and bool(SIGN.search(q)) and not HARD.search(q)  # короткие надписи на улице Qwen4 читает точнее
            read = (whole or bool(ONE.search(q))) and not sign and not HARD.search(q) and await self._ready()
            wild = (
                not whole
                and not DISH.search(q)
                and bool(
                    WILD.search(q)
                    or EAT.search(q)
                    and any(WILD.search(self._text(m)) for m in msgs if m is not users[-1] and m.get("role") != "system")
                )
            )
            read = read and not wild
            body["model"] = self.valves.read_model if read else self.valves.wild_model if wild else self.valves.smart_model
            if wild:  # первую фразу ответа модель изменить не может
                body["grammar"] = 'root ::= "%s" [^一-鿿㐀-䶿぀-ヿ가-힯]*' % (CALL if SICK.search(q) else NOT_EAT)
            keep = [m for m in recent if self._has(m)][-1 if read else 0 :]
            for m in msgs:
                if self._has(m) and m not in keep:
                    m["content"] = (self._text(m) + "\n[здесь была картинка]").strip()
            if read:
                start = next(i for i, m in enumerate(msgs) if m is keep[0])
                msgs[:] = [m for i, m in enumerate(msgs) if m.get("role") == "system" or i >= start]
                c = users[-1].get("content")
                users[-1]["content"] = (
                    [p for p in c if not str(p.get("text", "")).startswith("\n\n[ЗАМЕТКИ")]
                    if isinstance(c, list)
                    else c.split("\n\n[ЗАМЕТКИ")[0]
                )
                if whole:
                    self._add(users[-1], READ)
                if self.valves.back_after:
                    if self.back and not self.back.done():
                        self.back.cancel()
                    self.back = asyncio.create_task(self._return())
            else:
                long = whole or HARD.search(q)
                short = ("" if long else BRIEF) + (
                    ""
                    if whole
                    else (
                        WHERE + (LOCAL + self.valves.landmarks if self.valves.landmarks else "")
                        if PLACE.search(q)
                        else "" if long else SURE
                    )
                )
                short = "" if wild else READ if sign else short and "\n\n(" + short + ")"
                c = users[-1].get("content")
                if self._has(users[-1]) and not (
                    body.get("files") or meta.get("files") or (body.get("features") or {}).get("web_search")
                ):
                    # сообщение с фото не меняем, всё добавленное кладём следом: тогда сервер помнит разобранное фото и на следующий вопрос не читает его заново
                    more = [p for p in c if p.get("type") == "text" and p.get("text", "").startswith("\n\n")]
                    users[-1]["content"] = [p for p in c if p not in more]
                    more = "".join(p["text"] for p in more) + short
                    if more:
                        msgs.append({"role": "user", "content": more.strip()})
                elif short:
                    self._add(users[-1], short)
            if __event_emitter__:
                await __event_emitter__(
                    {
                        "type": "status",
                        "data": {
                            "description": "Текст с картинки читает Omni" if read else "Картинку смотрит Qwen4",
                            "done": True,
                        },
                    }
                )
            return body
        for m in msgs:
            if self._has(m):
                m["content"] = (self._text(m) + "\n[здесь была картинка]").strip()
        return body
