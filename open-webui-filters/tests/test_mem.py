import asyncio, json, re, sys

sys.path[:0] = [
    __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), p)
    for p in ("stub", "../filters")
]
from aiohttp import web
import personal_memory as P

U = "user-1"
W = []
MODE = {"fail": False, "sse": True}


async def mcp(r):
    j = await r.json()
    m = j["method"]
    if m == "notifications/initialized":
        return web.Response(status=202)
    if m == "initialize":
        res = {"protocolVersion": "2025-06-18"}
    else:
        n, a = j["params"]["name"], j["params"]["arguments"]
        if n == "bm_write":
            if MODE["fail"]:
                res = {"isError": True, "content": [{"type": "text", "text": "already exists"}]}
            else:
                W.append(a)
                res = {"content": [{"type": "text", "text": "ok"}]}
        else:
            s = 0.6 if "кот" in a["query"] else 0.3
            res = {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "results": [
                                    {
                                        "title": "Коты",
                                        "file_path": "people/cats.md",
                                        "score": s,
                                        "content": "Кот Барсик\n## Связи\n- x",
                                    }
                                ]
                            }
                        ),
                    }
                ]
            }
    d = {"jsonrpc": "2.0", "id": j["id"], "result": res}
    if MODE["sse"]:
        return web.Response(
            text="event: message\ndata: " + json.dumps(d) + "\n\n",
            content_type="text/event-stream",
            headers={"mcp-session-id": "s1"},
        )
    return web.json_response(d)


async def main():
    app = web.Application()
    app.router.add_post("/mcp", mcp)
    r = web.AppRunner(app)
    await r.setup()
    await web.TCPSite(r, "127.0.0.1", 18090).start()
    n = bad = 0

    async def t(msgs, want_saved=None, has="", hasnt="", model="assistant", user=U, meta=None, status=""):
        nonlocal n, bad
        W.clear()
        ev = []

        async def em(e):
            ev.append(e["data"]["description"])

        f = P.Filter()
        f.valves = P.Filter.Valves(user_servers=json.dumps({U: "http://127.0.0.1:18090/mcp"}))
        b = {
            "model": model,
            "messages": [{"role": "user" if i % 2 == 0 else "assistant", "content": x} for i, x in enumerate(msgs)],
        }
        await f.inlet(b, {"id": user}, meta or {}, em)
        last = b["messages"][-1]["content"]
        n += 1
        saved = re.search(r"\[заметка\] (.*)", W[0]["content"]).group(1) if W else None
        ok = saved == want_saved and has in last and (not hasnt or hasnt not in last) and status in " ".join(ev)
        bad += not ok
        print(
            "ok " if ok else "ПЛОХО",
            repr(msgs[-1][:60]),
            "→",
            saved,
            "|",
            W[0]["title"] if W else "",
            "|",
            ev,
            "" if ok else last,
        )

    S = "[Сохранено"
    await t(["запомни, что запасные ключи лежат в синей коробке"], "запасные ключи лежат в синей коробке", S, status="Сохранено")
    await t(["Запомни: у Ирины встреча 5 января"], "у Ирины встреча 5 января", S)
    await t(["запомни у нас новый номер кабинета 12"], "у нас новый номер кабинета 12", S)
    await t(["запиши: в субботу забрать посылку"], "в субботу забрать посылку", S)
    await t(["запиши что в субботу забрать посылку"], "в субботу забрать посылку", S)
    await t(["запиши в память: шины 205/55 R16"], "шины 205/55 R16", S)
    await t(["сохрани в заметки, что мастер придёт в среду"], "мастер придёт в среду", S)
    await t(["добавь в память мой размер обуви 43"], "мой размер обуви 43", S)
    await t(["Запомни пожалуйста, что код домофона сменили"], "код домофона сменили", S)
    await t(["заметка: купить лампочки"], "купить лампочки", S)
    await t(["запиши рецепт борща"], None, "", S)
    await t(["я купил новую дрель, запомни"], "я купил новую дрель", S)
    await t(["Гараж теперь закрывается на два замка. Запомни это, пожалуйста!"], "Гараж теперь закрывается на два замка", S)
    await t(["шины у нас 205/55 R16, запиши себе"], "шины у нас 205/55 R16", S)
    await t(["мастер придёт в среду, запиши в заметки"], "мастер придёт в среду", S)
    await t(["я купил новую дрель, запиши"], None, "", S)
    await t(["ты это запомнил?"], None, "", S)
    await t(["можешь запоминать то, что я говорю?"], None, "Начни сообщение со слова")
    await t(["ты умеешь запоминать"], None, "Начни сообщение со слова")
    await t(["как научиться запоминать слова"], None, "", "[")
    await t(["запиши мне план на день"], None, "", S)
    await t(["запомнил?"], None, "", S)
    await t(["запомни пароль от вайфая: qwerty123"], None, "Пароли, коды и номера карт я")
    await t(["запомни карту 4111 1111 1111 1111"], None, "Пароли, коды и номера карт я")
    await t(["запомни"], None, "Что запомнить?")
    await t(["как лучше хранить лук", "В сухом тёмном месте.", "запомни это"], "как лучше хранить лук / В сухом тёмном месте.", S)
    await t(["забудь, что ключи в коробке"], None, "Удалять заметки я не умею")
    await t(["удали это из памяти"], None, "Удалять заметки я не умею")
    await t(["запомни, что запасные ключи в коробке"], None, "", "[", model="qwen4-memory")
    await t(["запомни, что запасные ключи в коробке"], None, "", "[", user="чужой")
    await t(["как зовут кота"], None, "Барсик", status="Из памяти: Коты")
    await t(["как зовут кота"], None, "Барсик", status="отвечает Qwen4", model="qwen4-home", meta={"home_route": "smart"})
    await t(["почему небо голубое"], None, "", "[", status="ничего подходящего")
    await t(["почему небо голубое\n\n(Коротко: до 90 слов, без заголовков.)"], None, "", "ЗАМЕТКИ")
    await t(["привет, как дела"], None, "", "[")
    f = P.Filter()
    f.valves = P.Filter.Valves(user_servers=json.dumps({U: "http://127.0.0.1:18090/mcp"}))
    W.clear()
    for _ in range(2):
        await f.inlet({"model": "x", "messages": [{"role": "user", "content": "запомни: один раз"}]}, {"id": U}, {}, None)
    n += 1
    bad += len(W) != 1
    print("повтор не дублирует:", len(W) == 1)
    MODE["sse"] = False
    await t(["запомни: проверка без потока"], "проверка без потока", S)
    MODE["fail"] = True
    await t(["запомни: не выйдет"], None, "Память сейчас недоступна", status="Не удалось")
    await r.cleanup()
    await t(["запомни: сервер выключен"], None, "Память сейчас недоступна", status="Не удалось")
    await t(["как зовут кота"], None, "", "[", status="Память недоступна")
    print("всего", n, "плохо", bad)
    print()
    MODE["fail"] = False
    return bad


sys.exit(1 if asyncio.run(main()) else 0)
