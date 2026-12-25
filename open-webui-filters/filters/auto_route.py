"""
title: Диспетчер
version: 1.11
description: Сам выбирает, кто ответит. Заметки, погоду и короткое берёт быстрая LFM3, свежее из интернета находит автопоиск, объяснения, советы, код и длинные тексты пишет Qwen4. Если Qwen4 занята, вопрос уходит в поиск.
"""

import json, re
import httpx
from pydantic import BaseModel
from open_webui.models.config import Config
from open_webui.utils.plugin import get_function_module_from_cache

ASK = (
    "Ты диспетчер домашнего помощника. Реши, что нужно для ответа, и напиши одно слово: ПОИСК (нужны свежие данные из интернета: погода, цены, новости, расписания), "
    "ПАМЯТЬ (нужны личные заметки пользователя и его семьи), УМНАЯ (сложный расчёт, код, перевод на другой язык, длинный текст или разбор), "
    "ЗНАНИЯ (общий вопрос: факт, объяснение, совет, рецепт), САМА (приветствие, благодарность, настроение, шутка, вопрос о тебе, простой счёт, придумать или перевести пару слов)."
)
# Разговорные фразы: LFM3 выбирает ответ только из этих вариантов, иначе на «как дела» она говорит про свежие данные.
# Что написал человек, начало ответа, конец ответа.
SMALL = [
    (
        "утро",
        r"(с )?добр(ое|ым|ого) утр(о|ом|а)|с добрым утречком",
        ["Доброе утро!"],
        ["Хорошего дня.", "Как спалось?", "Чем помочь?"],
    ),
    ("день", r"добр(ый|ого) (день|дня)", ["Добрый день!"], ["Чем помочь?", "Как проходит день?"]),
    ("вечер", r"добр(ый|ого) вечер(а|ок)?", ["Добрый вечер!"], ["Как прошёл день?", "Чем помочь?"]),
    ("ночь", r"(спокойной|доброй) ночи|сладких снов", ["Спокойной ночи!", "Доброй ночи!"], ["Сладких снов.", "До завтра."]),
    (
        "привет",
        r"привет(ик|ики|ствую|ули)?|здравствуй(те)?|хай|салют",
        ["Привет!", "Привет-привет!"],
        ["Чем помочь?", "Я на связи.", "Что делаем сегодня?"],
    ),
    ("праздник", r"с рождеством( христовым)?", ["С Рождеством!"], ["Тепла и уюта твоему дому.", "Пусть праздник будет добрым."]),
    (
        "год",
        r"с (наступающим|новым годом|наступающим новым годом)",
        ["Спасибо, и тебя с праздником!"],
        ["Пусть год будет добрым.", "Здоровья и спокойствия твоему дому."],
    ),
    ("праздник", r"с праздником", ["Спасибо, и тебя с праздником!"], ["Хорошего дня."]),
    ("здесь", r"ты (тут|здесь|на связи)|ау|алло|есть кто(-нибудь)?", ["Да, я здесь.", "Я на связи."], ["Слушаю.", "Чем помочь?"]),
    ("настроение", r"как (твоё |твое |у тебя )?настроение", ["Отличное!", "Хорошее, спасибо!"], ["А у тебя?", "А твоё как?"]),
    (
        "дела",
        r"как (у тебя |твои |ты |оно )?(дела|делишки|жизнь|поживаешь|живёшь|живешь|сам|сама)( сегодня)?|как ты( там)?( сегодня)?|как у тебя день",
        ["Всё хорошо, спасибо!", "Всё отлично, спасибо!", "Всё в порядке, спасибо!"],
        ["А у тебя как?", "А ты как?", "Как у тебя день?"],
    ),
    (
        "новое",
        r"что (у тебя )?нового",
        ["У меня всё по-старому, я на связи."],
        ["А у тебя что нового?", "Если нужны новости, напиши «последние новости»."],
    ),
    (
        "занят",
        r"чем (ты )?(занимаешься|занят|занята)|что (ты )?делаешь",
        ["Жду твоих вопросов.", "Сижу на домашнем сервере и жду вопросов."],
        ["Чем помочь?"],
    ),
    (
        "кто",
        r"кто ты( такой| такая)?|ты кто( такой| такая)?|как тебя зовут|расскажи о себе|что (ты )?(умеешь|можешь)( делать)?",
        ["Я твой домашний помощник, работаю на сервере у тебя дома."],
        [
            "Отвечаю на вопросы, ищу свежее в интернете, читаю текст с фото, смотрю картинки и помню твои заметки. Сложное передаю Qwen4."
        ],
    ),
    (
        "хвалит",
        r"(какой |какая )?(ты )?(молодец|умница|умничка)|ты (просто )?(лучший|лучшая|классный|классная|супер|прелесть|чудо)",
        ["Спасибо, приятно слышать!", "Спасибо!"],
        ["Если что, я рядом.", "С тобой приятно работать."],
    ),
    (
        "спасибо",
        r"(большое |огромное )?(спасибо|спасибочки|спс|благодарю)( тебе)?( большое| огромное)?(,? (помог(ла|ло)?|выручил(а|о)?|за (помощь|ответ|совет|рецепт|подсказку)))?",
        ["Пожалуйста!", "Не за что!", "Всегда пожалуйста!"],
        ["Обращайся.", "Если что, я рядом."],
    ),
    (
        "завтра",
        r"до (завтра|встречи|свидания|связи|скорого)|увидимся",
        ["До встречи!", "До связи!"],
        ["Хорошего дня.", "Если что, я здесь."],
    ),
    ("пока", r"пока(-пока)?|бывай", ["Пока!"], ["Хорошего дня.", "Если что, я здесь."]),
    (
        "ясно",
        r"ок(ей)?|ага|угу|ясно|понятно|понял|поняла|хорошо|ладно|договорились|отлично|супер|класс(но)?|круто|здорово",
        ["Хорошо!", "Отлично!"],
        ["Если что, я здесь.", "Обращайся."],
    ),
]
T = "(?:" + "|".join(p for _, p, _, _ in SMALL) + "|большое|огромное|тебе|друг|дружище|помощник|всем|ну|и|а|очень|вот)"
TALK = re.compile(r"^\W*" + T + r"(?:\W+" + T + r")*\W*$", re.I)
FINE = re.compile(
    r"^\W*((у меня|я|мы|всё|все|тоже|и|да|очень|вполне|спасибо|пока|ну)\W+)*(хорошо|нормально|норм|отлично|неплохо|прекрасно|замечательно|супер|потихоньку|помаленьку|в порядке|лучше всех)(\W+(спасибо|тоже))*\W*$",
    re.I,
)
TIRED = re.compile(
    r"^\W*((у меня|я|мы|всё|все|тоже|да|ну|очень|сегодня|немного|так|что-то|хорошо|нормально|но|просто)\W+)*(устал[аи]?|не выспал(ся|ась|ись)|так себе|не очень)(\W+(немного|сегодня|сильно|очень|как-то|за день))*\W*$",
    re.I,
)


def small(q, prev="", said=""):
    "варианты ответа на разговорную фразу; пустой список, если это не она"
    if len(q) > 80:
        return []
    after = len(prev) < 80 and TALK.match(prev) and said.endswith("?")
    if after and FINE.match(q):
        return [
            a + " " + b for a in ("Отлично!", "Вот и славно!", "Приятно слышать!") for b in ("Чем помочь?", "Если что, я рядом.")
        ]
    if after and TIRED.match(q):
        return [
            a + " " + b
            for a in ("Понимаю.", "Бывает.")
            for b in ("Отдохни немного, дела подождут.", "Побереги себя, а я рядом, если что.")
        ]
    if not TALK.match(q):
        return []
    hit = {}
    for name, p, a, b in SMALL:
        m = re.search(r"(?<!\w)(?:" + p + r")(?!\w)", q, re.I)
        if m and name not in hit:
            hit[name] = (m.start(), a, b)
    if len(hit) > 1:
        hit.pop("ясно", None)
    if "хвалит" in hit:
        hit.pop("спасибо", None)
    parts = sorted(hit.values())
    out = [""]
    for i, (_, a, b) in enumerate(parts):
        out = [(o + " " + x).strip() for o in out for x in a[: 3 if len(parts) < 3 else 1]]
    return [o + " " + x for o in out for x in parts[-1][2]] if parts else []


YES = re.compile(r"^\W*(да|давай|ок|окей|хорошо|ага|угу|конечно|можно|хочу)\b", re.I)
MORE = re.compile(
    r"^\W*(а|и|но|ну|да|давай|нет|или|тогда|ещё|еще|подробн\w*|точно|уверен\w*|продолж\w*|дальше|короче|проще|перепиши|переделай|сократи|исправь|добавь|убери|замени|теперь|то есть|почему\W*$|зачем\W*$|как\W*$|где\W*$|когда\W*$|сколько\W*$)(\b|$)",
    re.I,
)
DEEP = re.compile(
    r"\b(подумай|подробн\w*|развёрнут\w*|развернут\w*|разбери|проанализируй|сравни|спроси (умную|квен\w*|qwen\w*)|пусть ответит (умная|qwen\w*))\b",
    re.I,
)
TEXT = re.compile(
    r"\b(напиши|составь|сочини|придумай|подготовь|сделай|переведи|проверь)\b.{0,60}\b(письм|пост\b|стать|текст|стих|поздравлен|тост|сказк|рассказ|план|резюме|объявлен|инструкци|скрипт|код|sql|макрос|формул|таблиц|претензи|заявлен|договор|презентаци|сценари|отзыв|описани|на латышск|на латвийск)",
    re.I | re.S,
)
PLAY = re.compile(r"\b(анекдот|шутк|пошути|загадк|загадай|сказк|стих|стишок|тост\b|историю|рифм|поздравлен)", re.I)
ASIA = re.compile(r"китайск|японск|корейск|иероглиф|[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", re.I)
TAIL = "\n\n(Коротко: до 90 слов, без заголовков.)"
WARM = "\n\n(Это просто разговор: ответь тепло и просто, одной-тремя фразами, без списков. Не притворяйся человеком.)"
SOLO = re.compile(
    r"\d|\b(придумай|назови|посчитай|сосчитай|сколько|перевед\w+|по-английски|по-русски|по-немецки|синоним\w*|рифм\w*|слов[оа]|как (будет|сказать|пишется|правильно))\b",
    re.I,
)
WHO = re.compile(
    r"\b(кто так(ой|ая|ие|ов)|кто это так|что за (фирма|компания|организация|предприятие|магазин|человек|место|город|село|остров|фильм|сериал|книга|группа|певица|певец|артист|актёр|актер|игра|программа|приложение)|чем (известен|известна|знаменит\w*|занимается (фирма|компания))|биографи\w+|(когда|где|в каком году) (родил\w+|умер\w*|основа\w+|создан\w*|построен\w*)|сколько лет (?!назад|надо|нужно))",
    re.I,
)
# «расскажи про …», «что ты знаешь о …», «ты не знаешь …»: сразу ищем в интернете, а не просим написать «поищи»
ABOUT = re.compile(
    r"\b(расскажи(те)?|рассказать|расскажешь|объясни(те)?|знаешь|знаете|слышал[аи]?|известно)\b[^.?!]{0,30}?\b(об?|обо|про)\s+(?!(себ|теб|тво|сво|это\b|эт(ом|ого|у|от|их|им)\W*(ещё|еще|раз|подробн\w*|$)|том\b|то\b|мне\b|меня\b|нас\b|нам\b|н[её]м\b|ней\b|них\b|него\b|не[её]\b))[\w-]{3,}"
    r"|\b(знаешь|слышал[аи]?)\s+(ли\s+)?(ты\s+)?(таки[ехм]\w*\s+|такого\s+|такую\s+)?(?!(как\w*|что|чего|чем|где|куда|когда|почему|зачем|сколько|кто|кого|чей|или|ли|ты|про|обо|меня|мен[яе]|нас|она|они|этого|эту|этот|язык\w*|\w+ский|\w+ского)\b)[а-яё-]{4,}",
    re.I,
)
LATV = re.compile(r"[āčēģīķļņšūž]|латышск|латвийск", re.I)
SEEN = re.compile(
    r"\b(фото\w*|картин\w*|снимк\w*|скрин\w*|изображен\w*|он|она|оно|они|его|её|ее|их|ему|ей|им|н[её]м|ней|них|это|этот|эта|эти|этой|этого|этому|этим|такой|такая|такое|там|тут|здесь|справа|слева|сверху|снизу|вверху|внизу|рядом|сзади|фон|фоне|цвет\w*|видно|видишь|написано)\b",
    re.I,
)
LAT = re.compile(
    r"[a-z]{2,}|[āčēģīķļņšūž]|\b(код\w*|скрипт\w*|макрос\w*|формул\w*|команд[аыу]\w*|терминал\w*|линукс\w*|винд\w*|эксел\w*|питон\w*|латышск\w*|латвийск\w*|английск\w*|немецк\w*|французск\w*|испанск\w*|итальянск\w*|по-\w+ски|перевед\w*|перевод\w*|сайт\w*|ссылк\w*|адрес\w*|почт\w*|программ\w*|приложени\w*|установ\w*|настро(ить|йк\w*|й)|сервер\w*|латиниц\w*)\b",
    re.I,
)
MINE = re.compile(
    r"\b(мой|моя|моё|мое|мою|мои|моих|моей|моего|моему|моим|моём|моем|моими|меня|нашей|нашего|наш|наша|нашу|наши|наших|нашем|нашему|нашими)\b",
    re.I,
)


class Filter:
    class Valves(BaseModel):
        priority: int = -20
        photo_turns: int = 4
        smart_model: str = "qwen4-home"
        ru_model: str = "qwen4-ru"
        asia_model: str = "qwen4-fast"
        router_port: int = 8081
        router_model: str = "lfm3"
        smart_port: int = 8080
        router_timeout: float = 12.0
        busy_timeout: float = 1.2

    def __init__(self):
        self.valves = self.Valves()

    @staticmethod
    def _text(m):
        c = m.get("content")
        return " ".join(p.get("text", "") for p in c if p.get("type") == "text") if isinstance(c, list) else c or ""

    @staticmethod
    async def _link(port):
        v = await Config.get_many("openai.api_base_urls", "openai.api_keys")
        keys = v.get("openai.api_keys") or []
        for i, u in enumerate(v.get("openai.api_base_urls") or []):
            if ":%d" % port in u:
                return u.rstrip("/"), {"Authorization": "Bearer " + (keys[i] if i < len(keys) else "")}
        raise LookupError("нет подключения %d" % port)

    async def _label(self, t):
        t = t if len(t) < 700 else t[:450] + " … " + t[-200:]
        u, h = await self._link(self.valves.router_port)
        async with httpx.AsyncClient(timeout=self.valves.router_timeout) as c:
            r = await c.post(
                u + "/chat/completions",
                headers=h,
                json={
                    "model": self.valves.router_model,
                    "messages": [{"role": "system", "content": ASK}, {"role": "user", "content": t}],
                    "max_tokens": 6,
                    "temperature": 0,
                    "chat_template_kwargs": {"enable_thinking": False},
                },
            )
            r.raise_for_status()
            w = re.sub(r"[^А-ЯЁ]", "", r.json()["choices"][0]["message"]["content"].upper())
        return next((x for x in ("ПОИСК", "ПАМЯТЬ", "УМНАЯ", "ЗНАНИЯ", "САМА") if w.startswith(x)), "")

    async def _state(self):
        "free, busy или down: /slots проходит через ту же очередь, что и ответы, поэтому зависшая модель тоже видна"
        try:
            u, h = await self._link(self.valves.smart_port)
            async with httpx.AsyncClient(timeout=httpx.Timeout(self.valves.busy_timeout, connect=1.0)) as c:
                r = await c.get(re.sub(r"/v1$", "", u) + "/slots", params={"fail_on_no_slot": 1}, headers=h)
            return "busy" if r.status_code == 503 else "free"
        except (httpx.ConnectError, httpx.ConnectTimeout, LookupError):
            return "down"
        except httpx.TimeoutException:
            return "busy"

    @staticmethod
    async def _noted(request, user, q):
        "всё, о чём спросили, есть в личных заметках: тогда интернет не нужен"
        try:
            web = (await get_function_module_from_cache(request, "auto_web"))[0]
            mem = (await get_function_module_from_cache(request, "personal_memory"))[0]
            url = json.loads(mem.valves.user_servers).get((user or {}).get("id"))
            words = [
                w[: min(6, max(3, len(w) - 2))].lower()
                for w in re.findall(r"[^\W\d_]{4,}", web.inlet.__func__.__globals__["core"](q))
            ]
            if not url or not words:
                return False
            text = " ".join(f + " " + t for f, t in await mem._lookup(url, q[:300])).lower()
            return all(w in text for w in words)
        except Exception:
            return False

    def _smart(self, *texts):
        "обычный русский вопрос идёт в вариант Qwen4, который не вставляет слова латиницей"
        return self.valves.smart_model if any(LAT.search(t) for t in texts) else self.valves.ru_model

    async def inlet(
        self, body: dict, __metadata__: dict = None, __event_emitter__=None, __request__=None, __user__: dict = None
    ) -> dict:
        meta = __metadata__ if isinstance(__metadata__, dict) else {}
        if meta.get("task") or str(body.get("model", "")).startswith("qwen4"):
            return body
        msgs = body.get("messages") or []
        users = [m for m in msgs if m.get("role") == "user"]
        photo = [
            isinstance(m.get("content"), list) and any(p.get("type") == "image_url" for p in m["content"])
            for m in users[-1 - self.valves.photo_turns :]
        ]
        if not users or photo[-1]:
            return body
        q = self._text(users[-1]).strip()
        photo = photo[-2:-1] == [True] or (any(photo) and bool(SEEN.search(q)))
        prev = self._text(users[-2]).strip() if len(users) > 1 else ""
        said = next((self._text(m).strip() for m in reversed(msgs) if m.get("role") == "assistant"), "")
        if not q:
            return body

        async def say(s):
            if __event_emitter__:
                await __event_emitter__({"type": "status", "data": {"description": s, "done": True}})

        try:
            try:
                note = (await get_function_module_from_cache(__request__, "personal_memory"))[0].inlet.__func__.__globals__
                if (
                    note["SAVE"].match(q)
                    or note["FORGET"].match(q)
                    or note["CAN"].search(q)
                    or ("?" not in q and note["SAVE_END"].search(q))
                ):
                    meta["home_route"], meta["home_image"] = "fast", "skip"
                    return body
            except Exception:
                pass
            try:
                web = await get_function_module_from_cache(__request__, "auto_web")
                web = web[0]
                if web.inlet.__func__.__globals__["again"](msgs) or web.kind(q, "" if photo else prev):
                    meta["home_route"], meta["home_image"] = "auto", "skip"
                    return body
            except Exception:
                pass
            asked = said.endswith("?") and YES.match(q) and len(q) < 40
            talk = small(q, prev, said) if not asked or len(prev) < 80 and TALK.match(prev) else []
            if talk:
                meta["home_route"], meta["home_image"], meta["home_talk"] = "fast", "skip", True
                body["messages"], body["temperature"] = [{"role": "user", "content": q}], 1
                body["grammar"] = "root ::= " + " | ".join('"%s"' % x for x in talk)
                return body
            if photo:
                meta["home_image"] = "ask"
                return body
            meta["home_image"] = "skip"
            follow = bool(prev and (asked or MORE.match(q) or len(q) < 12))
            label = await self._label(prev[-300:] + "\n" + q if follow else q)
            files = bool(body.get("files") or meta.get("files"))
            who = {"ПОИСК": "web", "УМНАЯ": "smart", "ЗНАНИЯ": "smart"}.get(label, "fast")
            hard = bool(LATV.search(q) or ASIA.search(q) or TEXT.search(q))
            deep = bool(DEEP.search(q))
            if label != "ПОИСК" and (hard or (label != "ПАМЯТЬ" and deep) or (label == "САМА" and PLAY.search(q))):
                who = "smart"
            elif files and label == "ЗНАНИЯ":
                who = "fast"
            if (
                not hard
                and not deep
                and not files
                and not MINE.search(q)
                and not PLAY.search(q)
                and ABOUT.search(q)
                and not await self._noted(__request__, __user__, q)
            ):
                who = "web"
                if await self._state() == "free":
                    await say("Отвечает Qwen4")
                    body["model"], meta["home_brief"] = self.valves.smart_model, True
            warm = label == "САМА" and who == "fast" and not files and not SOLO.search(q)
            st = await self._state() if warm else "down"
            if st != "down":
                if st == "busy":
                    await say("Qwen4 занята другим вопросом, ответит следом")
                body["model"] = self._smart(q, prev, said)
                c = users[-1].get("content")
                users[-1]["content"] = c + [{"type": "text", "text": WARM}] if isinstance(c, list) else (c or "") + WARM
            if who == "web" and (MINE.search(q) or files):
                who = "fast"
            if who == "smart":
                st = await self._state()
                if st == "free":
                    await say("Отвечает Qwen4")
                elif label == "ЗНАНИЯ" and not files and not hard and not MINE.search(q):
                    who = "web"
                elif st == "busy":
                    await say("Qwen4 занята другим вопросом, ответит следом")
                else:
                    who = "fast"
                    await say("Qwen4 не отвечает, отвечает LFM3")
            if (
                who == "smart"
                and label == "ЗНАНИЯ"
                and not hard
                and not deep
                and not files
                and not MINE.search(q)
                and WHO.search(q)
            ):
                body["model"] = self.valves.smart_model
                who, meta["home_brief"] = "web", True
            if who == "smart":
                body["model"] = self.valves.asia_model if ASIA.search(q) else self._smart(q, prev, said)
                if label == "ЗНАНИЯ" and not hard and not deep and not files and len(re.findall(r"[а-яё]", q, re.I)) > len(q) / 2:
                    c = users[-1].get("content")
                    users[-1]["content"] = c + [{"type": "text", "text": TAIL}] if isinstance(c, list) else (c or "") + TAIL
            meta["home_route"] = who
            meta["home_query"] = prev[-200:] + " " + q if follow else q
        except Exception as e:
            await say("Диспетчер: " + type(e).__name__)
        return body
