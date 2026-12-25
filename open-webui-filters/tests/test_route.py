import sys, asyncio, json, re, types

sys.path[:0] = [
    __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), p)
    for p in ("stub", "../filters")
]
from aiohttp import web
import auto_route as A, importlib
from open_webui.utils import plugin

A_ports = dict(router_port=18081, smart_port=18080)
STATE = {"slots": 200, "delay": 0, "label": "САМА", "seen": []}


async def chat(r):
    j = await r.json()
    assert r.headers["Authorization"] == "Bearer k1"
    assert j["model"] == "lfm3"
    STATE["seen"].append(j["messages"][1]["content"])
    if STATE["label"] == "500":
        return web.Response(status=500)
    return web.json_response({"choices": [{"message": {"content": STATE["label"]}}]})


async def slots(r):
    assert r.headers["Authorization"] == "Bearer k0"
    assert r.query.get("fail_on_no_slot") == "1"
    await asyncio.sleep(STATE["delay"])
    return web.json_response([], status=STATE["slots"])


FRESH = re.compile(r"(курс (доллар|евро)|новост)", re.I)
WEATHER = re.compile("погод", re.I)


def again(m):
    return "поищи" if m[-1]["content"].strip().lower() == "поищи" and len(m) > 1 else ""


import auto_web as AW

core = AW.core


class W:
    @staticmethod
    def kind(q, prev=""):
        return "web" if FRESH.search(q) else "weather" if WEATHER.search(q) else None

    async def inlet(self):
        return again, core


async def run(msgs, label="САМА", slots_=200, delay=0, model="helper", meta=None, body_extra=None, user=None):
    STATE.update(label=label, slots=slots_, delay=delay, seen=[])
    ev = []

    async def em(e):
        ev.append(e["data"]["description"])

    f = A.Filter()
    f.valves = A.Filter.Valves(**A_ports)
    m = meta if meta is not None else {}
    b = {
        "model": model,
        "messages": [dict(role=("user" if i % 2 == 0 else "assistant"), content=x) for i, x in enumerate(msgs)],
        **(body_extra or {}),
    }
    out = await f.inlet(b, m, em, None, user)
    return out["model"], m.get("home_route"), ev, len(STATE["seen"]), STATE["seen"][-1] if STATE["seen"] else ""


async def main():
    apps = []
    for port, path, h, meth in ((18081, "/v1/chat/completions", chat, "POST"), (18080, "/slots", slots, "GET")):
        app = web.Application()
        app.router.add_route(meth, path, h)
        r = web.AppRunner(app)
        await r.setup()
        await web.TCPSite(r, "127.0.0.1", port).start()
        apps.append(r)
    plugin.MODS["auto_web"] = W()
    import personal_memory as PM

    plugin.MODS["personal_memory"] = PM.Filter()
    U = {"id": "u1"}
    plugin.MODS["personal_memory"].valves.user_servers = '{"u1": "http://x"}'
    NOTES = []

    async def lookup(url, q):
        return NOTES

    plugin.MODS["personal_memory"]._lookup = lookup
    n = bad = 0

    async def t(name, exp, *a, **k):
        nonlocal n, bad
        n += 1
        got = await run(*a, **k)
        ok = (
            got[:2] == exp[:2]
            and (len(exp) < 3 or got[3] == exp[2])
            and (len(exp) < 4 or exp[3] in " ".join(got[2]))
            and (len(exp) < 5 or exp[4] == got[4])
        )
        bad += not ok
        print("ok " if ok else "ПЛОХО", name, got)

    S, R = "qwen4-home", "qwen4-ru"
    await t("привет", ("helper", "fast", 0), ["привет"])
    await t("привет, как дела", ("helper", "fast", 0), ["Привет, как дела?"])

    # разговорные фразы: ответ только из готовых вариантов, без обращения к моделям
    async def talk(q, start, before=(), yes=True):
        nonlocal n, bad
        n += 1
        STATE.update(label="САМА", seen=[])
        m = {}
        f = A.Filter()
        f.valves = A.Filter.Valves(**A_ports)
        ms = [dict(role=("user" if i % 2 == 0 else "assistant"), content=x) for i, x in enumerate([*before, q])]
        out = await f.inlet({"model": "helper", "messages": ms}, m, None, None)
        g = out.get("grammar", "")
        ok = (
            (
                bool(g)
                and m.get("home_talk") is True
                and len(out["messages"]) == 1
                and not STATE["seen"]
                and g.startswith('root ::= "' + start)
                and g.count('"') % 2 == 0
            )
            if yes
            else not g and not m.get("home_talk") and len(out["messages"]) == len(ms)
        )
        bad += not ok
        print("ok " if ok else "ПЛОХО", "разговор:", q, g[:90])

    for q, st in (
        ("Привет! Как дела?", "Привет! Всё хорошо"),
        ("Спасибо, помог", "Пожалуйста!"),
        ("Что нового?", "У меня всё"),
        ("Чем занимаешься?", "Жду"),
        ("Как настроение?", "Отличное!"),
        ("С Рождеством!", "С Рождеством!"),
        ("Ты молодец", "Спасибо"),
        ("Ок", "Хорошо!"),
        ("Что ты умеешь?", "Я твой"),
    ):
        await talk(q, st)
    await talk("Нормально, спасибо", "Отлично!", ["Как дела?", "Всё хорошо, спасибо! А у тебя как?"])
    await talk("хорошо", "Отлично!", ["Привет! Как дела?", "Привет! Всё отлично! А ты как?"])
    await talk("Устала немного", "Понимаю.", ["Привет", "Привет! Как прошёл день?"])
    await talk("Спасибо!", "Пожалуйста!", ["Сколько варить яйца?", "Вкрутую 10 минут."])
    for q in (
        "как дела у Ирины?",
        "Привет! Посчитай 5 + 7",
        "спасибо, а теперь переведи на английский",
        "пока не знаю, что выбрать",
        "мне грустно",
    ):
        await talk(q, "", yes=False)
    await talk("хорошо", "", ["Как сварить борщ?", "Свари бульон. Рассказать подробнее?"], yes=False)
    await talk("и " * 39 + "х", "", yes=False)
    # живой разговор: Qwen4, если свободна, иначе LFM3 без ожидания
    await t("грустно", (R, "fast", 1), ["мне грустно"], label="САМА")
    await t("грустно, Qwen4 занята", (R, "fast", 1, "следом"), ["мне грустно"], label="САМА", slots_=503)
    for q in (
        "сколько будет 15% от 2400",
        "назови три имени для кота",
        "как будет по-английски чайник",
        "придумай название пекарне",
    ):
        await t("простое: " + q, ("helper", "fast", 1), [q], label="САМА")
    STATE.update(label="САМА", slots=200, delay=0)
    f = A.Filter()
    f.valves = A.Filter.Valves(**A_ports)
    w = await f.inlet({"model": "helper", "messages": [{"role": "user", "content": "поболтаем?"}]}, {}, None, None)
    n += 1
    ok = w["messages"][-1]["content"].endswith("Не притворяйся человеком.)") and "grammar" not in w
    bad += not ok
    print("ok " if ok else "ПЛОХО", "подсказка для разговора")
    # латиница нужна: код, переводы, названия в вопросе или в прошлом ответе
    for q, lb in (
        ("напиши скрипт для бэкапа", "УМНАЯ"),
        ("чем iPhone лучше", "ЗНАНИЯ"),
        ("переведи на английский: доброе утро", "УМНАЯ"),
        ("какой сайт у рижского зоопарка", "ЗНАНИЯ"),
    ):
        await t("латиница: " + q, (S, "smart", 1), [q], label=lb)
    await t(
        "латиница в прошлом ответе",
        (S, "smart", 1),
        ["почему не ставится", "Запусти sudo apt install", "почему?"],
        label="ЗНАНИЯ",
    )
    await t("письмо по-русски", (R, "smart", 1), ["напиши поздравление маме"], label="УМНАЯ")
    await t("спасибо!", ("helper", "fast", 0), ["спасибо!"])
    await t("спасибо + вопрос", (R, "smart", 1), ["спасибо, а почему небо голубое?"], label="ЗНАНИЯ")
    await t("запомни", ("helper", "fast", 0), ["запомни, что курс доллара был 0,93"])
    await t("запомни в конце", ("helper", "fast", 0), ["я купил новую дрель, запомни"])
    await t("можешь запоминать", ("helper", "fast", 0), ["можешь запоминать, что я говорю?"])
    await t("забудь", ("helper", "fast", 0), ["забудь про погоду"])
    await t("запиши рецепт", (R, "smart", 1), ["запиши рецепт борща"], label="ЗНАНИЯ")
    await t("погода", ("helper", "auto", 0), ["какая погода завтра"])
    await t("курс", ("helper", "auto", 0), ["курс доллара"])
    await t("поищи", ("helper", "auto", 0), ["сколько живут коты", "лет 15", "поищи"])
    await t("знания", (R, "smart", 1, "Отвечает Qwen4"), ["почему небо голубое"], label="ЗНАНИЯ")
    await t("знания, Qwen4 занята", ("helper", "web", 1), ["почему небо голубое"], label="ЗНАНИЯ", slots_=503)
    await t("знания, Qwen4 зависла", ("helper", "web", 1), ["почему небо голубое"], label="ЗНАНИЯ", delay=3)
    await t("личное, занята", (R, "smart", 1, "следом"), ["почему у меня болит спина"], label="ЗНАНИЯ", slots_=503)
    await t("умная, занята", (S, "smart", 1, "следом"), ["напиши скрипт на python"], label="УМНАЯ", slots_=503)
    await t("кто такой, свободна", (S, "web", 1, "Отвечает Qwen4"), ["кто такой Наполеон"], label="ЗНАНИЯ")
    await t("кто такой, занята", ("helper", "web", 1), ["кто такой Наполеон"], label="ЗНАНИЯ", slots_=503)
    await t("кто такой, из памяти", ("helper", "fast", 1), ["кто такая Ирина"], label="ПАМЯТЬ")
    await t("сколько лет назад", (R, "smart", 1), ["сколько лет назад вымерли динозавры"], label="ЗНАНИЯ")
    # «расскажи про», «что ты знаешь о»: сразу поиск, отвечает Qwen4, занята или выключена — LFM3
    for q in (
        "Хорошо, что ты можешь мне рассказать о хомяке Карбышева?",
        "Ты не знаешь хомяков Карбышей ?",
        "расскажи про Наполеона",
        "что ты знаешь об улитках ахатинах?",
        "знаешь ли ты такого художника Рериха",
        "что известно про этот вулкан Этна",
    ):
        for lb in ("ЗНАНИЯ", "САМА", "ПАМЯТЬ"):
            await t("расскажи: " + q[:40] + " " + lb, (S, "web", 1, "Отвечает Qwen4"), [q], label=lb)
    await t("расскажи, Qwen4 занята", ("helper", "web", 1), ["расскажи про Наполеона"], label="ЗНАНИЯ", slots_=503)
    for q, lb, exp in (
        ("знаешь, я устал", "САМА", (R, "fast")),
        ("ты знаешь английский?", "САМА", (S, "fast")),
        ("расскажи о себе подробнее", "САМА", (R, "smart")),
        ("что ты знаешь про мою кошку", "ПАМЯТЬ", ("helper", "fast")),
        ("расскажи сказку про лису", "САМА", (R, "smart")),
        ("расскажи, как сварить борщ", "ЗНАНИЯ", (R, "smart")),
        ("знаешь, как пройти в музей", "ЗНАНИЯ", (R, "smart")),
        ("расскажи подробно про инфляцию", "ЗНАНИЯ", (R, "smart")),
        ("объясни про это ещё раз", "ЗНАНИЯ", (R, "smart")),
        ("расскажи об этом подробнее", "ЗНАНИЯ", (R, "smart")),
        ("расскажи про нашу поездку", "ПАМЯТЬ", ("helper", "fast")),
        ("расскажи про то, что мы обсуждали", "ЗНАНИЯ", (R, "smart")),
    ):
        await t("не поиск: " + q, exp, [q], label=lb)
    NOTES[:] = [("Питомцы", "Дома живут Барон и Клякса, корм лежит в кладовке")]
    await t("расскажи про того, кто есть в заметках", ("helper", "fast"), ["что ты знаешь про Клякса?"], label="ПАМЯТЬ", user=U)
    await t("в заметках есть только часть слов", (S, "web"), ["расскажи про хомяка Клякса Бич"], label="ПАМЯТЬ", user=U)
    NOTES[:] = []
    await t("поиск", ("helper", "web", 1), ["кто выиграл евровидение"], label="ПОИСК")
    await t("поиск про личное", ("helper", "fast", 1), ["когда мой рейс"], label="ПОИСК")
    await t("память", ("helper", "fast", 1), ["как зовут нашего кота"], label="ПАМЯТЬ")
    await t("сама", ("helper", "fast", 1), ["придумай имя коту"], label="САМА")
    await t("пост, метка САМА", (R, "smart", 1), ["напиши пост для фейсбука про открытие пекарни"], label="САМА")
    await t("латышский", (S, "smart", 1), ["переведи на латышский: добрый день"], label="САМА")
    await t("по-латышски", (S, "smart", 1), ["Labdien, vai jūs varētu man palīdzēt?"], label="САМА")
    await t(
        "подробнее",
        (R, "smart", 1, "", "почему небо голубое\nподробнее"),
        ["почему небо голубое", "Потому что рассеяние.", "подробнее"],
        label="ЗНАНИЯ",
    )
    await t(
        "а ночью?",
        (R, "smart", 1, "", "почему небо голубое\nа ночью?"),
        ["почему небо голубое", "Потому что рассеяние.", "а ночью?"],
        label="ЗНАНИЯ",
    )
    await t(
        "да на вопрос",
        (S, "smart", 1, "", "напиши скрипт\nда"),
        ["напиши скрипт", "Готово. Добавить проверку ошибок?", "да"],
        label="УМНАЯ",
    )
    await t("хорошо на вопрос", (S, "smart", 1), ["напиши скрипт", "Готово. Добавить проверку ошибок?", "хорошо"], label="УМНАЯ")
    await t("хорошо без вопроса", ("helper", "fast", 0), ["напиши скрипт", "Готово.", "хорошо"], label="УМНАЯ")
    await t(
        "новая тема",
        ("helper", "fast", 1, "", "как зовут нашего сантехника"),
        ["почему небо голубое", "Потому.", "как зовут нашего сантехника"],
        label="ПАМЯТЬ",
    )
    await t("файл", ("helper", "fast", 1), ["что в этом договоре про сроки"], label="ЗНАНИЯ", body_extra={"files": [{"id": 1}]})
    await t(
        "файл, умная", (R, "smart", 1), ["сделай подробный разбор договора"], label="УМНАЯ", body_extra={"files": [{"id": 1}]}
    )
    await t("служебное", ("helper", None, 0), ["почему небо голубое"], label="ЗНАНИЯ", meta={"task": "title_generation"})
    await t("уже qwen4", ("qwen4-fast", None, 0), ["почему небо голубое"], label="ЗНАНИЯ", model="qwen4-fast")
    await t("ошибка диспетчера", ("helper", None, 1, "Диспетчер"), ["почему небо голубое"], label="500")
    await t("непонятная метка", ("helper", "fast", 1), ["почему небо голубое"], label="Небо голубое")

    async def tail(q, label, exp):
        nonlocal n, bad
        STATE.update(label=label, slots=200, delay=0)
        f = A.Filter()
        f.valves = A.Filter.Valves(**A_ports)
        b = {"model": "helper", "messages": [{"role": "user", "content": q}]}
        await f.inlet(b, {}, None, None)
        got = (b["model"], b["messages"][0]["content"].endswith("заголовков.)"))
        n += 1
        bad += got != exp
        print("ok " if got == exp else "ПЛОХО", "хвост", q, got)

    await tail("почему небо голубое", "ЗНАНИЯ", ("qwen4-ru", True))
    await tail("кто такая Вайра Вике-Фрейберга", "ЗНАНИЯ", ("qwen4-home", False))
    await tail("подробно расскажи, почему небо голубое", "ЗНАНИЯ", ("qwen4-ru", False))
    await tail("напиши план урока", "ЗНАНИЯ", ("qwen4-ru", False))
    await tail("What is inflation?", "ЗНАНИЯ", ("qwen4-home", False))
    await tail("расскажи анекдот", "САМА", ("qwen4-ru", False))
    await tail("как по-китайски спасибо", "САМА", ("qwen4-fast", False))
    await tail("сколько будет 17% от 2400", "УМНАЯ", ("qwen4-ru", False))
    await tail("придумай имя коту", "САМА", ("helper", False))

    async def ph(name, msgs, label, exp):
        nonlocal n, bad
        STATE.update(label=label, slots=200, delay=0, seen=[])
        f = A.Filter()
        f.valves = A.Filter.Valves(**A_ports)
        m = {}
        b = {
            "model": "helper",
            "messages": [{"role": "user" if i % 2 == 0 else "assistant", "content": x} for i, x in enumerate(msgs)],
        }
        await f.inlet(b, m, None, None)
        got = (b["model"], m.get("home_route"), m.get("home_image"), len(STATE["seen"]))
        n += 1
        bad += got != exp
        print("ok " if got == exp else "ПЛОХО", name, got)

    I = [{"type": "text", "text": "что это"}, {"type": "image_url", "image_url": {"url": "x"}}]
    await ph("фото прямо сейчас", [I], "ЗНАНИЯ", ("helper", None, None, 0))
    await ph("про фото дальше", [I, "Кот.", "а какой породы?"], "ЗНАНИЯ", ("helper", None, "ask", 0))
    await ph("погода после фото", [I, "Кот.", "какая погода завтра"], "ЗНАНИЯ", ("helper", "auto", "skip", 0))
    await ph("спасибо после фото", [I, "Кот.", "спасибо"], "ЗНАНИЯ", ("helper", "fast", "skip", 0))
    await ph("запомни после фото", [I, "Кот.", "запомни, это Барсик"], "ЗНАНИЯ", ("helper", "fast", "skip", 0))
    await ph("через вопрос", [I, "Кот.", "ясно", "Да.", "почему небо голубое"], "ЗНАНИЯ", ("qwen4-ru", "smart", "skip", 1))
    await ph("через вопрос о фото", [I, "Кот.", "ясно", "Да.", "а что справа от него?"], "ЗНАНИЯ", ("helper", None, "ask", 0))
    await ph("давно было фото", [I, "Кот."] + ["вопрос", "Да."] * 4 + ["а что справа от него?"], "САМА", (R, "fast", "skip", 1))
    await ph("новости через вопрос", [I, "Кот.", "ясно", "Да.", "какие новости в Риге"], "ЗНАНИЯ", ("helper", "auto", "skip", 0))
    b = {
        "model": "helper",
        "messages": [
            {"role": "user", "content": [{"type": "text", "text": "что тут"}, {"type": "image_url", "image_url": {"url": "x"}}]}
        ],
    }
    f = A.Filter()
    print("картинка", (await f.inlet(b, {}, None, None))["model"])
    await apps[1].cleanup()
    await t("Qwen4 выключена, знания", ("helper", "web", 1), ["почему небо голубое"], label="ЗНАНИЯ")
    await t("Qwen4 выключена, код", ("helper", "fast", 1, "не отвечает"), ["напиши скрипт на python"], label="УМНАЯ")
    plugin.MODS.clear()
    await t("без автопоиска", ("helper", "fast", 1), ["как зовут кота"], label="ПАМЯТЬ")
    print("всего", n, "плохо", bad)
    await apps[0].cleanup()
    return bad


sys.exit(1 if asyncio.run(main()) else 0)
