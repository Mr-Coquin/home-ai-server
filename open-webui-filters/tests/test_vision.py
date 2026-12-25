import sys, asyncio

sys.path[:0] = [
    __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), p)
    for p in ("stub", "../filters")
]
from aiohttp import web
import auto_vision as V
from open_webui.models.config import Config

Config.data["openai.api_base_urls"] = ["http://127.0.0.1:18080/v1", "http://127.0.0.1:18081/v1"]
S = {"ids": ["/srv/x", "omni"], "chat": []}


async def models(r):
    assert r.headers["Authorization"] == "Bearer k1"
    return web.json_response({"data": [{"id": i} for i in S["ids"]]})


async def chat(r):
    S["chat"].append((await r.json())["model"])
    return web.json_response({})


IMG = {"type": "image_url", "image_url": {"url": "data:x"}}


async def main():
    app = web.Application()
    app.router.add_get("/v1/models", models)
    app.router.add_post("/v1/chat/completions", chat)
    r = web.AppRunner(app)
    await r.setup()
    await web.TCPSite(r, "127.0.0.1", 18081).start()
    n = bad = 0

    async def t(name, want, msgs, tail=None, model="assistant", meta=None, f=None, back=0, read="omni-home"):
        nonlocal n, bad
        f = f or V.Filter()
        f.valves = V.Filter.Valves(
            port=18081, read_model=read, back_after=back, landmarks="Ратуша (красный кирпич, часы на башне)"
        )
        ev = []

        async def em(e):
            ev.append(e["data"]["description"])

        b = {"model": model, "messages": [{"role": ro, "content": c} for ro, c in msgs]}
        await f.inlet(b, meta, em)
        n += 1
        last = V.Filter._text(b["messages"][-1])
        got = "читать" if "целиком" in last else "коротко" if "Коротко" in last else ""
        ok = b["model"] == want and (tail is None or got == tail)
        bad += not ok
        print("ok " if ok else "ПЛОХО", name, "→", b["model"], got, ev)
        return b, f

    p = lambda s: [{"type": "text", "text": s}, IMG]
    O, Q = "omni-home", "qwen4-home"
    for q in [
        "что тут написано?",
        "прочитай",
        "перепиши текст",
        "Что написано на этой бумажке?",
        "какой текст на фото",
        "распознай чек",
        "что здесь пишут",
    ]:
        await t(q, O, [("user", p(q))], "читать")
    for q in [
        "что на вывеске написано",
        "Что написано на вывеске?",
        "какая надпись на кольце",
        "что написано на табличке",
        "прочитай указатель",
    ]:
        await t(q, Q, [("user", p(q))], "читать")
    for q in ["какая сумма?", "сколько к оплате?", "какой номер телефона", "до какого числа оплатить?", "какая тут дата"]:
        await t(q, O, [("user", p(q))], "")
    for q in ["что это?", "что на фото", "какая это порода", "опиши картинку", "что за деталь", ""]:
        await t(q or "(без текста)", Q, [("user", p(q))], "коротко")
    G = "qwen4-wild"
    for q in [
        "Это съедобный гриб?",
        "что это за гриб?",
        "это лисички?",
        "что за ягода",
        "ядовитое растение?",
        "это опята?",
        "опиши подробно этот гриб",
        "какие тут грибы",
    ]:
        await t(q, G, [("user", p(q))], "")
    for q in [
        "что это за блюдо с грибами?",
        "сколько стоят грибы?",
        "что за лисичка",
        "опять эта деталь, что это",
        "рыжик на фото, какая порода",
        "есть ли на фото кот?",
        "первая строчка о чём?",
    ]:
        b, _ = await t(q, Q, [("user", p(q))])
    await t("надпись на банке с грибами", O, [("user", p("прочитай, что написано на банке с грибами"))], "читать")
    b, _ = await t("гриб: первая фраза", G, [("user", p("это съедобный гриб?"))], "")
    assert b["grammar"].startswith('root ::= "Есть нельзя')
    b, _ = await t("гриб: уже съели", G, [("user", p("мы съели этот гриб, ребёнка тошнит"))], "")
    assert b["grammar"].startswith('root ::= "Звони 112')
    b, _ = await t("не гриб: без первой фразы", Q, [("user", p("что на фото?"))], "коротко")
    assert "grammar" not in b
    await t(
        "можно есть после гриба",
        G,
        [("user", p("что на фото?")), ("assistant", "Похоже на гриб в лесу."), ("user", "а его можно есть?")],
        "",
    )
    await t(
        "есть ли, но не про грибы",
        Q,
        [("user", p("что на фото?")), ("assistant", "Кот."), ("user", "а есть ли на нём ошейник?")],
        "коротко",
    )
    w = lambda b: "Местные здания" in V.Filter._text(b["messages"][-1])
    for q in [
        "Что это за здание и где оно?",
        "что за памятник",
        "какой это город?",
        "Где это?",
        "где это снято",
        "что это за место",
        "какая это церковь",
        "что за дом на фото",
        "какая страна",
        "где мы?",
    ]:
        b, _ = await t(q, Q, [("user", p(q))], "коротко")
        assert w(b) and "Ратуша" in V.Filter._text(b["messages"][-1])
    for q in [
        "где это купить?",
        "красное место на руке, что это",
        "что растёт в огороде",
        "домашний кот какой породы",
        "что за статуэтка",
        "что на фото?",
    ]:
        b, _ = await t(q, Q, [("user", p(q))], "коротко")
        assert not w(b), q
    b, _ = await t("подробно про здание", Q, [("user", p("опиши подробно это здание"))], "")
    assert w(b)
    b, _ = await t(
        "вопрос про место после фото",
        Q,
        [("user", p("что на фото?")), ("assistant", "Дворец."), ("user", "а где это находится?")],
        "коротко",
    )
    assert w(b)
    b, _ = await t("надпись на здании читает Omni", O, [("user", p("что написано на здании?"))], "читать")
    assert not w(b)
    for q in ["Что купили и на какую сумму?", "что тут заказали и какая сумма", "за что заплатили и какая дата"]:
        await t(q, Q, [("user", p(q))])
    for q in ["сколько стоит этот хлеб?", "какая цена", "сколько стоят яблоки"]:
        await t(q, Q, [("user", p(q))], "коротко")
    for q in ["что написано в заказе", "какая сумма заказа?"]:
        await t(q, O, [("user", p(q))])
    for q in [
        "переведи текст",
        "прочитай и переведи",
        "посчитай сумму чека",
        "что означает эта надпись",
        "разбери договор",
        "опиши подробно",
        "что не так с проводкой?",
    ]:
        await t(q, Q, [("user", p(q))], "")
    await t("вопрос после фото", Q, [("user", p("что это?")), ("assistant", "Кот."), ("user", "а какого цвета?")], "коротко")
    await t("чтение после фото", O, [("user", p("что это?")), ("assistant", "Чек."), ("user", "прочитай его")], "читать")
    b, _ = await t(
        "погода после фото",
        "assistant",
        [("user", p("что это?")), ("assistant", "Кот."), ("user", "какая погода завтра")],
        "",
        meta={"home_image": "skip"},
    )
    assert b["messages"][0]["content"] == "что это?\n[здесь была картинка]"
    await t(
        "через два вопроса",
        "assistant",
        [("user", p("что это?")), ("assistant", "Кот."), ("user", "ясно"), ("assistant", "ок"), ("user", "привет")],
        "",
    )
    await t("без картинок", "assistant", [("user", "прочитай")], "")
    await t("выбрана Qwen4", "qwen4-think", [("user", p("прочитай"))], "", model="qwen4-think")
    await t("Omni выключена", Q, [("user", p("прочитай"))], "", read="")
    await t(
        "заметки не мешают",
        Q,
        [("user", p("что это?") + [{"type": "text", "text": "\n\n[ЗАМЕТКИ ИЗ МОЕЙ ЛИЧНОЙ ПАМЯТИ] прочитай, что написано"}])],
        "коротко",
    )
    b, _ = await t(
        "заметки не попадают в чтение",
        O,
        [("user", p("прочитай") + [{"type": "text", "text": "\n\n[ЗАМЕТКИ ИЗ МОЕЙ ЛИЧНОЙ ПАМЯТИ] тайна"}])],
        "читать",
    )
    assert "тайна" not in V.Filter._text(b["messages"][0])
    b, _ = await t(
        "то же после фото",
        O,
        [("user", p("что это?")), ("assistant", "Чек."), ("user", "прочитай его\n\n[ЗАМЕТКИ ИЗ МОЕЙ ЛИЧНОЙ ПАМЯТИ] тайна")],
        "читать",
    )
    assert "тайна" not in b["messages"][-1]["content"]
    ph = {"role": "user", "content": p("что это?")}
    b, _ = await t(
        "фото не меняется, хвост отдельно",
        Q,
        [("user", p("что это?") + [{"type": "text", "text": "\n\n[ЗАМЕТКИ ИЗ МОЕЙ ЛИЧНОЙ ПАМЯТИ] кот Барсик"}])],
        "коротко",
    )
    m = b["messages"]
    assert (
        m[0] == ph
        and len(m) == 2
        and m[1]["role"] == "user"
        and "Барсик" in m[1]["content"]
        and m[1]["content"].endswith("не называй съедобным.)")
    ), m
    b, _ = await t("подробный вопрос без хвоста", Q, [("user", p("опиши подробно"))], "")
    assert len(b["messages"]) == 1
    b, _ = await t("с документом хвост внутри", Q, [("user", p("что это?"))], "коротко", meta={"files": [{"id": 1}]})
    assert len(b["messages"]) == 1
    T = [
        ("user", p("что это?")),
        ("assistant", "Кот."),
        ("user", "какой породы?"),
        ("assistant", "Дворняга."),
        ("user", "а что справа от него?"),
    ]
    b, _ = await t("второй вопрос о фото", Q, T, "коротко", meta={"home_image": "ask"})
    assert b["messages"][0] == ph and len(b["messages"]) == 5
    b, _ = await t(
        "второй вопрос не о фото", "assistant", T[:4] + [("user", "почему небо голубое?")], "", meta={"home_image": "skip"}
    )
    assert "здесь была картинка" in b["messages"][0]["content"]
    L = [("user", p("старое фото")), ("assistant", "ок")] + [("user", "вопрос"), ("assistant", "ответ")] * 5
    b, _ = await t("новое фото, старое убрано", Q, L + [("user", p("что это?"))], "коротко")
    assert "здесь была картинка" in b["messages"][0]["content"] and b["messages"][-2] == ph
    b, _ = await t("Omni без старой переписки", O, L + [("user", p("прочитай"))], "читать")
    assert len(b["messages"]) == 1
    b, _ = await t(
        "Omni: вопрос после чтения", O, L + [("user", p("прочитай")), ("assistant", "Чек 6,43"), ("user", "какая сумма?")], ""
    )
    assert len(b["messages"]) == 3
    b, _ = await t("служебное", "assistant", [("user", p("прочитай"))], "", meta={"task": "title"})
    assert isinstance(b["messages"][0]["content"], str)
    S["ids"] = ["/srv/x"]
    await t("Omni нет на сервере", Q, [("user", p("прочитай"))], "")
    S["ids"].append("omni")
    b, f = await t("возврат LFM3", O, [("user", p("прочитай"))], back=1)
    await t("второе чтение", O, [("user", p("прочитай"))], f=f, back=1)
    await asyncio.sleep(1.6)
    n += 1
    ok = len(S["chat"]) == 1 and S["chat"][0] == "lfm3"
    bad += not ok
    print("ok " if ok else "ПЛОХО", "LFM3 вызвана один раз", S["chat"])
    await r.cleanup()
    await t("сервер недоступен", Q, [("user", p("прочитай"))], "")
    print("всего", n, "плохо", bad)
    return bad


sys.exit(1 if asyncio.run(main()) else 0)
