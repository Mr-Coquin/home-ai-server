import sys, asyncio, json

sys.path[:0] = [
    __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), p)
    for p in ("stub", "../filters")
]
from aiohttp import web
import auto_web as W
from open_webui.models.config import Config

Config.data["openai.api_base_urls"] = ["http://127.0.0.1:18080/v1", "http://127.0.0.1:18081/v1"]
S = {"q": [], "say": "Карбыш — это обыкновенный хомяк.", "code": 200, "chat": [], "health": 200, "busy": 503}
RES = [
    {"title": "Обыкновенный хомяк — Википедия", "url": "https://ru.wikipedia.org/wiki/X", "content": "Кладовые до 90 кг."},
    {"title": "Кто такой карбыш", "url": "https://glav-dacha.ru/a", "content": "Карбыш — народное название."},
    {"title": "Третий", "url": "https://t.lv/", "content": "3"},
    {"title": "Четвёртый", "url": "https://f.lv/", "content": "4"},
]


async def search(r):
    S["q"].append(dict(r.query))
    return web.json_response({"results": RES})


async def chat(r):
    j = await r.json()
    assert r.headers["Authorization"] == "Bearer k1"
    S["chat"].append(j)
    return web.json_response({"choices": [{"message": {"content": S["say"]}}]}, status=S["code"])


async def slots(r):
    S["slot"] = S.get("slot", 0) + 1
    return web.json_response([], status=S["busy"])


async def health(r):
    assert r.headers["Authorization"] == "Bearer k0"
    return web.json_response({}, status=S["health"])


async def main():
    A = []
    for port, rs in (
        (18888, [("/search", search, "GET")]),
        (18081, [("/v1/chat/completions", chat, "POST")]),
        (18080, [("/health", health, "GET"), ("/slots", slots, "GET")]),
    ):
        app = web.Application()
        [app.router.add_route(m, path, h) for path, h, m in rs]
        r = web.AppRunner(app)
        await r.setup()
        await web.TCPSite(r, "127.0.0.1", port).start()
        A.append(r)
    n = bad = 0

    def ok(name, c, info=""):
        nonlocal n, bad
        n += 1
        bad += not c
        print("ok " if c else "ПЛОХО", name, info if not c else "")

    async def run(q, meta=None, model="assistant", before=()):
        f = W.Filter()
        f.valves = f.Valves(searxng_url="http://127.0.0.1:18888/search", fast_port=18081, smart_port=18080)

        async def page(c, u, q=""):
            return "" if not u else "ТЕКСТ СТРАНИЦЫ " * 200

        f._page = page
        ev = []
        S["q"].clear()
        S["chat"].clear()

        async def em(e):
            if e["type"] == "status":
                ev.append(e["data"]["description"])

        b = {
            "model": model,
            "messages": [{"role": "user" if i % 2 == 0 else "assistant", "content": x} for i, x in enumerate([*before, q])],
        }
        await f.inlet(b, {"home_route": "auto", "home_image": "skip"} if meta is None else meta, em)
        return b, ev

    Q = "Подожди, ну ты можешь поищи в интернете, расскажи мне про хомяка Кармаша."
    b, ev = await run(Q)
    t = b["messages"][-1]["content"]
    ok("запрос очищен", S["q"][0]["q"] == "хомяка Кармаша", S["q"])
    ok("LFM3 справилась: модель прежняя", b["model"] == "assistant" and len(S["chat"]) == 1 and "Qwen4" not in ev[-1], ev)
    ok(
        "вопрос без команды поиска",
        "Вопрос: Подожди, ну ты можешь, расскажи мне про хомяка Кармаша." in t.replace(" ,", ","),
        t[-700:],
    )
    ok("подсказка про голос", "надиктовать голосом" in t and "фразу «поищи в интернете» в ответе не пиши" in t)
    ok(
        "проба видит тот же текст и системную подсказку",
        S["chat"][0]["messages"][-1]["content"] == t
        and S["chat"][0]["messages"][0] == {"role": "system", "content": "Сегодня . Ты помощник."},
        S["chat"][0]["messages"][0],
    )
    S["say"] = "Точно не знаю, таких данных в найденном нет. Напиши «поищи в интернете», и я проверю."
    b, ev = await run(Q)
    ok("LFM3 сдалась: отвечает Qwen4", b["model"] == "qwen4-home" and ev[-1].endswith(", отвечает Qwen4"), ev)
    b, ev = await run("поищи", before=["расскажи про карбыша", "Не знаю."])
    ok("короткое «поищи» берёт прошлый вопрос", S["q"][0]["q"] == "карбыша" and b["model"] == "qwen4-home", S["q"])
    S["health"] = 503
    b, ev = await run(Q)
    ok("Qwen4 выключена: остаётся LFM3", b["model"] == "assistant")
    S["health"] = 200
    S["code"] = 500
    b, ev = await run(Q)
    ok("ошибка пробы: остаётся LFM3", b["model"] == "assistant" and "web_results" in b["messages"][-1]["content"])
    S["code"] = 200
    b, ev = await run("какие новости в Риге")
    ok("новости без пробы", not S["chat"] and b["model"] == "assistant" and "3–5 новостей" in b["messages"][-1]["content"])
    b, ev = await run(
        "расскажи про хомяка карбыша", meta={"home_route": "web", "home_image": "skip", "home_brief": True}, model="qwen4-home"
    )
    t = b["messages"][-1]["content"]
    ok(
        "краткий поиск для Qwen4",
        not S["chat"]
        and S["q"][0]["q"] == "хомяка карбыша"
        and "[3]" in t
        and "[4]" not in t
        and "до 90 слов" in t
        and 600 < t.count("ТЕКСТ СТРАНИЦЫ ") * 15 + 100 < 900,
        (len(t), t.count("ТЕКСТ СТРАНИЦЫ ")),
    )
    b, ev = await run(Q, meta={})
    ok("другая модель без диспетчера: проба не нужна", not S["chat"] and "web_results" in b["messages"][-1]["content"])
    b, ev = await run("почему небо голубое")
    ok("без поиска ничего не меняет", b["messages"][-1]["content"] == "почему небо голубое" and not ev)
    S["say"] = "1. Qwen4, 2. LFM3"
    T5 = "Окей, хорошо, например, а ты можешь мне рассказать сейчас, какие топ 5 открытых моделей айишных есть, которые можно установить на компьютер?"
    b, ev = await run(T5, meta={"home_route": "auto", "home_image": "skip"})
    ok(
        "топ-5 моделей: ищем сразу",
        S["q"]
        and S["q"][0]["q"]
        == "какие топ 5 открытых моделей ИИ есть, которые можно установить на компьютер %d"
        % __import__("datetime").date.today().year
        and "Вопрос просит список" in b["messages"][-1]["content"],
        S["q"],
    )
    b, ev = await run("Хорошо, так поищи в интернете.", before=[T5, "Свежих данных у меня нет, напиши «поищи в интернете»."])
    ok(
        "«так поищи»: ищем прошлый вопрос",
        S["q"]
        and S["q"][0]["q"].startswith("какие топ 5 открытых моделей")
        and "Вопрос: Окей, хорошо" in b["messages"][-1]["content"],
        (S["q"], b["messages"][-1]["content"][-500:]),
    )
    S["busy"] = 200
    b, ev = await run(T5, meta={"home_route": "auto", "home_image": "skip"})
    ok("список: сразу Qwen4, без пробы", b["model"] == "qwen4-home" and not S["chat"], (b["model"], len(S["chat"])))
    b, ev = await run(Q)
    ok("не список: сначала LFM3", b["model"] == "assistant" and len(S["chat"]) == 1)
    S["busy"] = 503
    b, ev = await run(T5, meta={"home_route": "auto", "home_image": "skip"})
    ok("список, Qwen4 занята: пробует LFM3", b["model"] == "assistant" and len(S["chat"]) == 1)
    for q in (
        "Посоветуй хорошие сериалы этого года",
        "какие новинки кино вышли",
        "какие праздники в этом году выпадают на пятницу",
        "какие сейчас есть лучшие телефоны до 300 евро",
        "топ 10 фильмов 2026",
        "что сейчас идёт в кино",
        "какие нейросети умеют рисовать",
        "расскажи мне, какой процессор сейчас лучше взять",
    ):
        ok("свежее: " + q, W.Filter.kind(q) == "web")
    for q in (
        "какой сегодня день",
        "сколько сейчас времени",
        "что сейчас делать, если болит голова",
        "какой лучший способ сварить рис",
        "какие у меня сейчас планы",
        "напиши письмо про лучшие телефоны этого года",
        "расскажи мне сказку",
    ):
        ok("не свежее: " + q, W.Filter.kind(q) is None)
    for a in (
        "Точного ответа по этому запросу у меня нет, а в найденном только про перевод слов.",
        "Материал о другом, ответа нет.",
    ):
        ok("сдалась: " + a[:30], bool(W.GAVE_UP.search(a)))
    for a in ("Лучшие модели: Qwen4, LFM3 и Gemma.", "Магазин открыт до 22:00. Источник: rimi.lv"):
        ok("не сдалась: " + a[:30], not W.GAVE_UP.search(a))

    # модель начала с «свежих данных у меня нет»: ответ подменяется найденным
    async def talk(q, pieces, meta=None, say="Закат в 15:47. Источник: t.lv.", finish=True):
        f = W.Filter()
        f.valves = f.Valves(searxng_url="http://127.0.0.1:18888/search", fast_port=18081, smart_port=18080)

        async def page(c, u, q=""):
            return ""

        f._page = page
        ev = []
        S["q"].clear()
        S["chat"].clear()
        S["say"] = say

        async def em(e):
            ev.append(e["data"].get("description") or e["type"])

        m = {"message_id": "m1", "home_route": "smart", "home_image": "skip", **(meta or {})}
        await f.inlet(
            {"model": "assistant", "messages": [{"role": "user", "content": q + "\n\n(Коротко: до 90 слов, без заголовков.)"}]},
            m,
            em,
        )
        out = ""
        first = None
        for i, x in enumerate(pieces + ([None] if finish else [])):
            e = {
                "id": "c",
                "choices": [
                    {"index": 0, "delta": {"content": x} if x is not None else {}, "finish_reason": "stop" if x is None else None}
                ],
            }
            r = await f.stream(e, m, em)
            c = r["choices"][0]["delta"].get("content") or ""
            out += c
            if c and first is None:
                first = i
        return out, first, ev

    o, k, ev = await talk(
        "Во сколько сегодня закат?", ["Све", "жих", " данных", " у меня", " нет,", " напиши", " «поищи", " в интернете»."]
    )
    ok(
        "заглушка заменена",
        o == "Закат в 15:47. Источник: t.lv."
        and S["q"][0]["q"] == "Во сколько сегодня закат"
        and any(x.startswith("Из интернета") for x in ev),
        (o, S["q"], ev),
    )
    o, k, ev = await talk("Почему небо голубое?", ["Из-за", " рассеяния", " света."])
    ok("обычный ответ идёт сразу", o == "Из-за рассеяния света." and k == 0 and not S["q"], (o, k))
    o, k, ev = await talk("Что за снег?", ["Све", "жий снег", " белый."])
    ok("похожее начало не теряется", o == "Свежий снег белый." and k == 1 and not S["q"], (o, k))
    o, k, ev = await talk("Есть ли жизнь на Марсе?", ["Нет", ",", " пока", " не нашли", " следов."])
    ok("«Нет, пока не нашли» не заглушка", o == "Нет, пока не нашли следов." and not S["q"], (o, k))
    o, k, ev = await talk("Есть?", ["Нет"])
    ok("короткий ответ дописан в конце", o == "Нет", o)
    o, k, ev = await talk(
        "Во сколько сегодня закат?",
        ["Свежих данных у меня нет."],
        say="Таких данных в найденном нет. Напиши «поищи в интернете», и я проверю.",
    )
    ok("обе сдались: без просьбы поискать", "поищи" not in o and o.startswith("Таких данных"), o)
    o, k, ev = await talk("Во сколько у меня поезд?", ["Свежих данных у меня нет."])
    ok("личное не ищем", o == "Свежих данных у меня нет." and not S["q"], o)
    RES2 = list(RES)
    RES.clear()
    o, k, ev = await talk("Во сколько сегодня закат?", ["Свежих данных", " у меня нет."])
    RES.extend(RES2)
    ok("поиск пуст: прежний ответ целиком", o == "Свежих данных у меня нет.", o)
    f = W.Filter()
    ok(
        "чужие события не трогает",
        await f.stream(b"data: x", {}, None) == b"data: x"
        and await f.stream({"choices": []}, {"message_id": "z"}, None) == {"choices": []},
    )

    # Википедия и обычная страница
    class R:
        def __init__(s, j):
            s.j = j

        def json(s):
            return s.j

    class C:
        async def get(s, u, params=None, headers=None):
            s.a = u, params
            return R({"query": {"pages": [{"extract": "Обыкновенный хомяк\n\n(лат. Cricetus)   карбыш " + "а" * 3000}]}})

    f = W.Filter()
    c = C()
    p = await f._page(c, "https://ru.wikipedia.org/wiki/%D0%9E%D0%B1_%D1%8D")
    ok(
        "Википедия через API",
        p.startswith("Обыкновенный хомяк (лат. Cricetus) карбыш")
        and len(p) == 1300
        and c.a[0] == "https://ru.wikipedia.org/w/api.php"
        and c.a[1]["titles"] == "Об э",
        (c.a, p[:60]),
    )
    import re

    async def html(r):
        return web.Response(text=S["html"], content_type="text/html")

    app = web.Application()
    app.router.add_get("/", html)
    r = web.AppRunner(app)
    await r.setup()
    await web.TCPSite(r, "127.0.0.1", 18090).start()

    async def pub(u):
        return True

    f._public = pub
    async with W.httpx.AsyncClient() as cl:
        S["html"] = "<table><td>Домен: Эукариоты Царство: Животные Подцарство: Эуметазои</td></table>" + "".join(
            "<p>Обычный абзац статьи номер %d, в котором больше тридцати пяти знаков.</p>" % i for i in range(10)
        )
        p = await f._page(cl, "http://127.0.0.1:18090/")
        ok("таблица не лезет вперёд", "Эукариоты" not in p and p.startswith("Обычный абзац"), p[:80])
        S["html"] = (
            "<table><tr><td>Понедельник: с 9:00 до 21:00, перерыв с 13:00 до 14:00</td></tr></table><p>Короткий абзац, но длиннее тридцати пяти знаков.</p>"
        )
        p = await f._page(cl, "http://127.0.0.1:18090/")
        ok("мало текста: таблицу берём", "Понедельник" in p, p)
        S["html"] = (
            "<h2>Оглавление</h2>"
            + "<p>Вступление про то, как важны нейросети и почему их ставят дома.</p>" * 1
            + "".join("<p>Вода номер %d, которая к делу совсем не относится, просто текст.</p>" % i for i in range(60))
            + "<h2>1. Qwen4-35B</h2><p>Открытая модель Qwen4-35B, её можно установить на домашний компьютер.</p><h2>2. Gemma 4</h2><p>Модель Gemma 4 от Google хорошо работает на слабой видеокарте.</p><h3>3. LFM3</h3><p>LFM3 самая быстрая.</p>"
        )
        p = await f._page(
            cl, "http://127.0.0.1:18090/", "какие топ 5 открытых моделей ИИ есть, которые можно установить на компьютер"
        )
        ok(
            "список: заголовки и нужные абзацы",
            p.startswith("Разделы страницы: 1. Qwen4-35B; 2. Gemma 4; 3. LFM3")
            and "Открытая модель Qwen4-35B" in p
            and "Модель Gemma 4" in p
            and len(p) <= 1300,
            p[:300],
        )
        S["html"] = (
            "<nav><a>Menu 5 item</a></nav><div class=card><a href=/1>Samsung Galaxy A57</a></div><div><a href=/2>Xiaomi Redmi Note 15 Pro</a><span>299 €</span></div><div><b>Google Pixel 9a</b></div><a>О компании</a>"
            + "".join("<p>Абзац %d о том, что в телефонах важны экран и камера, а цена до 300 евро.</p>" % i for i in range(12))
        )
        p = await f._page(cl, "http://127.0.0.1:18090/", "какие сейчас есть лучшие телефоны до 300 евро")
        ok(
            "список: названия из карточек",
            "Названия на странице: Samsung Galaxy A57; Xiaomi Redmi Note 15 Pro; Google Pixel 9a" in p and "Menu 5" not in p,
            p[:260],
        )
        S["html"] = "<p>Вступление про то, как важны нейросети и почему их ставят дома.</p>" + "".join(
            "<p>Вода номер %d, которая к делу совсем не относится, просто текст.</p>" % i for i in range(60)
        )
        p = await f._page(cl, "http://127.0.0.1:18090/", "почему нейросети ставят дома")
        ok("не список: без заголовков", "Разделы" not in p and p.startswith("Вступление"), p[:120])
    print("всего", n, "плохо", bad)
    for x in A + [r]:
        await x.cleanup()
    return bad


sys.exit(1 if asyncio.run(main()) else 0)
