#!/usr/bin/env python3
"""Подбирает быстрые настройки для работающего сервиса llama-server. Меряет, файлы сервиса не меняет.

    sudo python3 autotune_llama_server.py --photo фото.jpg --mmproj новый-mmproj.gguf --bin /opt/llama-vision/llama-server

Берёт команду запуска у самого сервиса, по очереди меняет в ней ключи и меряет чтение, письмо, фото и видеопамять.
Сделан для больших MoE-моделей, у которых эксперты лежат в обычной памяти, а остальное на видеокарте.
На время замеров сервис остановлен, в конце он запускается снова, даже после ошибки или Ctrl+C.
Результаты: таблица на экране и autotune.json рядом со скриптом. Библиотеки не нужны."""

import argparse, base64, json, os, random, re, shlex, signal, subprocess, sys, threading, time, urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--photo")
ap.add_argument("--mmproj", help="файл зрения, подготовленный mmproj_to_q8")
ap.add_argument("--bin", help="llama-server с правкой MTMD_WEIGHTS_IN_RAM")
ap.add_argument("--unit", default="llama-server")
ap.add_argument("--pid", type=int, help="для проверки без systemd: взять команду у этого процесса")
ap.add_argument(
    "--neighbour", type=int, help="порт соседнего llama-server на той же видеокарте: итоговый вариант проверим рядом с ним"
)
ap.add_argument("--reserve", type=int, default=80, help="сколько МиБ видеопамяти оставить свободными")
ap.add_argument("--any-answer", action="store_true", help="не проверять ответы, только для стенда с пустой моделью")
A = ap.parse_args()
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "autotune.json")
RES, child = [], None
WORDS = "дом река город утро лес письмо мост ветер книга окно дорога море поезд сад голос время работа зима хлеб птица камень огонь лодка берег осень свет рынок школа врач завод".split()
WRITE = [
    "Объясни простыми словами, почему небо голубое.",
    "Напиши рецепт борща на четверых, по шагам.",
    "Напиши на Python функцию, которая находит повторы в списке, и поясни код.",
]


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True).stdout.strip()


def current():
    "команда, окружение и права работающего сервиса"
    pid = A.pid or int(sh("systemctl", "show", "-p", "MainPID", "--value", A.unit) or 0)
    if not pid:
        sys.exit("Сервис %s не запущен, замеры не начаты" % A.unit)
    raw = lambda n: open("/proc/%d/%s" % (pid, n), "rb").read()
    st = raw("status").decode()
    ids = lambda k: [int(x) for x in re.search(r"^" + k + r":[ \t]*(.*)$", st, re.M).group(1).split()]
    env = dict(x.split("=", 1) for x in raw("environ").decode().split("\0") if "=" in x)
    return (
        pid,
        [x.decode() for x in raw("cmdline").split(b"\0")[:-1]],
        env,
        ids("Uid")[0],
        ids("Gid")[0],
        ids("Groups"),
        os.readlink("/proc/%d/cwd" % pid),
    )


def change(argv, new):
    "new: {ключ: значение}; None убирает ключ вместе со значением, False убирает ключ без значения, bin меняет саму программу"
    argv = list(argv)
    for k, v in new.items():
        if k == "bin":
            argv[0] = v
        elif v is False:
            argv = [x for x in argv if x != k]
        elif k in argv:
            i = argv.index(k)
            argv[i : i + 2] = [] if v is None else [k, str(v)]
        elif v is not None:
            argv += [k, str(v)]
    return argv


def opt(argv, k, d=None):
    return argv[argv.index(k) + 1] if k in argv else d


def ask(port, path, body=None, timeout=600):
    h = {"Content-Type": "application/json", "Authorization": "Bearer " + KEY}
    r = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), json.dumps(body).encode() if body is not None else None, h)
    with urllib.request.urlopen(r, timeout=timeout) as f:
        return json.loads(f.read())


def chat(port, text, n, model=None, photo=None, **kw):
    c = (
        text
        if not photo
        else [{"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + photo}}]
    )
    b = {
        "messages": [{"role": "user", "content": c}],
        "max_tokens": n,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False},
        **kw,
    }
    if model:
        b["model"] = model
    t = time.time()
    j = ask(port, "/v1/chat/completions", b)
    return j["choices"][0]["message"].get("content") or "", j.get("timings") or {}, time.time() - t


def gpu():
    "занято моделью, свободно, поколение PCIe"
    apps = dict(
        re.findall(r"(\d+), (\d+)", sh("nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"))
    )
    q = sh(
        "nvidia-smi", "--query-gpu=memory.free,pcie.link.gen.current,pcie.link.width.current", "--format=csv,noheader,nounits"
    ).split(", ")
    return int(apps.get(str(child.pid if child else 0), 0)), int(q[0]) if q[0].isdigit() else -1, "x".join(q[1:])


def stop():
    global child
    if child and child.poll() is None:
        child.send_signal(signal.SIGTERM)
        try:
            child.wait(60)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    child = None


def show(new):
    return " ".join("%s %s" % (k, "(убрать)" if v is None or v is False else v) for k, v in new.items()) or "как в сервисе"


def extra(argv):
    "переменные для программы с правкой"
    return {"MTMD_WEIGHTS_IN_RAM": "1", "LD_LIBRARY_PATH": os.path.dirname(A.bin)} if A.bin and argv[0] == A.bin else {}


def start(argv):
    "запустить и дождаться готовности; вернёт None или причину отказа"
    global child
    stop()
    log = "/tmp/autotune_llama_server.log"
    with open(log, "wb") as f:
        child = subprocess.Popen(
            argv,
            env={**ENV, **extra(argv)},
            cwd=CWD,
            user=UID,
            group=GID,
            extra_groups=GROUPS,
            stdout=f,
            stderr=subprocess.STDOUT,
        )
    t = time.time()
    while time.time() - t < 600:
        if child.poll() is not None:
            bad = [
                re.sub(r"^[\d.]+ \w ", "", x)
                for x in open(log, errors="replace").read().splitlines()
                if re.search(r"error|failed|out of memory|invalid|MoE cache", x, re.I)
            ]
            return "не запустился: " + (" / ".join(bad[:3] + bad[3:][-2:])[:600] or "код %s" % child.returncode)
        try:
            ask(PORT, "/health", timeout=3)
            return None
        except Exception:
            time.sleep(1)
    return "не ответил за 10 минут"


def text_of(n):
    "около n токенов, каждый раз новый текст"
    s = " ".join(random.choice(WORDS) for _ in range(n * 2))
    k = len(ask(PORT, "/tokenize", {"content": s})["tokens"])
    return s[: int(len(s) * n / k)]


def run(name, new, read=(100, 500, 2500), write=3, photo=False):
    argv = change(BASE, new)
    print("\n>>> %s: %s" % (name, show(new)), flush=True)
    r = {"name": name, "new": new, "error": None, "read": {}, "answers": []}
    RES.append(r)
    try:
        t = time.time()
        r["error"] = start(argv)
        if r["error"]:
            return r
        r["load_s"] = round(time.time() - t, 1)
        for q in ("Привет", text_of(2100)):
            chat(PORT, q, 16, cache_prompt=False)  # прогрев
        for n in read:
            best = None
            for _ in range(2):
                link = []
                th = threading.Timer(0.7, lambda: link.append(gpu()[2]))
                th.start()
                _, tm, _ = chat(PORT, "Ответь одним словом: понятно. Текст: " + text_of(n), 1, cache_prompt=False)
                th.cancel()
                r["pcie"] = max(link + [r.get("pcie", "")])
                if best is None or tm["prompt_ms"] < best["prompt_ms"]:
                    best = tm
            r["read"][n] = round(best["prompt_ms"] / 1000, 2)
        got = made = ms = 0
        dn = da = 0
        for q in WRITE[:write]:
            a, tm, _ = chat(PORT, q, 256, cache_prompt=False)
            made += tm["predicted_n"]
            ms += tm["predicted_ms"]
            dn += tm.get("draft_n") or 0
            da += tm.get("draft_n_accepted") or 0
            r["answers"].append(a)
        r["write"] = round(made / ms * 1000, 1)
        r["mtp"] = round(100 * da / dn) if dn else None
        a, b = (
            chat(PORT, "Столица Италии? Ответь одним словом.", 8)[0],
            chat(PORT, "Сколько будет 17*23? Ответь только числом.", 8)[0],
        )
        r["sane"] = A.any_answer or ("Рим" in a and "391" in b)
        if not r["sane"]:
            r["error"] = "неверные ответы на проверку: %r, %r" % (a, b)
        if photo and A.photo:
            a, tm, s = chat(PORT, "Что на картинке? Ответь по-русски двумя предложениями.", 120, photo=PHOTO, cache_prompt=False)
            r["photo"] = {
                "first_s": round(tm["prompt_ms"] / 1000, 1),
                "all_s": round(s, 1),
                "tokens": tm["prompt_n"],
                "answer": a,
            }
        r["qwen_mib"], r["free_mib"], _ = gpu()
        r["total"] = round(r["read"][100] + 200 / r["write"], 1) if 100 in r["read"] else None
        print(
            "    чтение 100/500/2500: %s с, письмо %s ток/с, черновики %s %%, видеопамять %s, свободно %s МиБ, PCIe %s%s"
            % (
                "/".join(str(r["read"].get(n, "-")) for n in (100, 500, 2500)),
                r["write"],
                r["mtp"],
                r["qwen_mib"],
                r["free_mib"],
                r.get("pcie"),
                ", фото: первое слово %(first_s)s с" % r["photo"] if "photo" in r else "",
            ),
            flush=True,
        )
    except Exception as e:
        r["error"] = "%s: %s" % (type(e).__name__, e)
        if child and child.poll() is not None:
            r["error"] += ", процесс упал с кодом %s" % child.returncode
    finally:
        if r["error"]:
            print("    ОШИБКА: " + r["error"], flush=True)
        json.dump(RES, open(OUT, "w"), ensure_ascii=False, indent=1)
    return r


def roomy(r):
    return r["free_mib"] < 0 or r["free_mib"] >= A.reserve


def good(r):
    "годится: без ошибок, есть запас видеопамяти, длинный текст читает не медленнее нынешнего"
    return r and not r["error"] and r.get("total") and roomy(r) and r["read"].get(2500, 0) <= RES[0]["read"][2500] * 1.1


def best(eye):
    "самый быстрый из годных с выбранным зрением; если разница меньше 4 %, берём тот, что проще"
    ok = [r for r in RES if good(r) and all(r["new"].get(k) == v for k, v in eye.items() if k != "-ub")]
    top = min((r["total"] for r in ok), default=0)
    return next((r for r in ok if r["total"] <= top * 1.04), RES[0])


def pair():
    "итоговый вариант рядом с соседом: большая модель пишет, а соседний сервер в это время отвечает всеми своими моделями"
    ids = [m["id"] for m in ask(A.neighbour, "/v1/models")["data"]]
    out, box, LONG = [], [], text_of(2000)
    th = threading.Thread(target=lambda: box.append(chat(PORT, "Напиши длинный рассказ о маяке.", 500, cache_prompt=False)))
    th.start()
    for m, q in [(i, "Столица Италии?") for i in ids] + [(ids[0], "Ответь одним словом: понятно. Текст: " + LONG)]:
        try:
            a, _, s = chat(A.neighbour, q, 60, model=m)
            out.append("%s: %.1f с, %s" % (m.split("/")[-1], s, a[:80].replace("\n", " ")))
        except Exception as e:
            out.append("%s: ОШИБКА %s" % (m.split("/")[-1], getattr(e, "code", "") or e))
        out[-1] += ", свободно %s МиБ" % gpu()[1]
    th.join()
    out.append(
        "Большая модель дописала %s токенов, %.1f ток/с" % (box[0][1]["predicted_n"], box[0][1]["predicted_per_second"])
        if box
        else "Большая модель: ОШИБКА"
    )
    return out


PID, BASE, ENV, UID, GID, GROUPS, CWD = current()
PORT = int(opt(BASE, "--port", 8080))
KEY = open(opt(BASE, "--api-key-file")).read().split()[0] if "--api-key-file" in BASE else opt(BASE, "--api-key", "none")
PHOTO = base64.b64encode(open(A.photo, "rb").read()).decode() if A.photo else None
signal.signal(signal.SIGTERM, lambda *a: sys.exit("остановлен"))
try:
    if A.pid:
        os.kill(PID, signal.SIGTERM)
        time.sleep(3)
    else:
        subprocess.run(["systemctl", "stop", A.unit], check=True)
    if A.neighbour:
        try:
            chat(
                A.neighbour, "Привет", 4, model=ask(A.neighbour, "/v1/models")["data"][0]["id"]
            )  # сосед должен уже занимать своё место на видеокарте
        except Exception as e:
            print("Сосед на порту %d не ответил: %s" % (A.neighbour, e))
    base = run("как сейчас", {}, photo=True)
    if base["error"]:
        sys.exit("Нынешние настройки не заработали, дальше не меряю")
    eye = {}
    if A.mmproj:
        ways = [("зрение на процессоре, новый файл", {"--mmproj": A.mmproj})]
        if A.bin:
            card = {"bin": A.bin, "--no-mmproj-offload": False, "--mmproj": A.mmproj}
            ways = [("зрение на видеокарте", card), ("зрение на видеокарте, пачка 1536", {**card, "-ub": 1536})] + ways
        for name, new in ways:
            v = run(name, new, read=(100,), write=1, photo=True)
            if not v["error"] and roomy(v) and (not A.photo or v["photo"]["first_s"] < base["photo"]["first_s"] * 0.7):
                eye = new
                break
    pin = {**eye, "-lm": "none"}
    run("закреплённая память", pin)
    run("закреплённая память, пачка 1024", {**pin, "-ub": 1024})
    cache = {**pin, "--moe-cache-mib": 64, "--spec-draft-n-ubatch": 256}
    for ub in (None, 1536, 1024):
        cache.update({"-ub": ub} if ub else {})
        c = run("кэш экспертов" + (", пачка %s" % ub if ub else ""), dict(cache))
        if not c["error"] and roomy(c):
            break
    if not c["error"]:
        half = run("кэш, половина промахов на процессоре", {**cache, "--moe-cache-cpu-share": 0.5})
        up = 0.8 if not half["error"] and half["write"] > c["write"] else 0.25
        run("кэш, доля процессора %s" % up, {**cache, "--moe-cache-cpu-share": up})
    b = best(eye)
    for name, n in [("черновики по 1", 1), ("черновики по 3", 3), ("черновики по 4", 4)]:
        run("%s, %s" % (b["name"], name), {**b["new"], "--spec-draft-n-max": n}, read=(100,))
    b = best(eye)
    for ub in (None, 1536, 1024):
        if ub and int(opt(change(BASE, b["new"]), "-ub", 512)) <= ub:
            continue
        last = run(
            "ИТОГ: " + b["name"] + (", пачка %s" % ub if ub else ""), {**b["new"], **({"-ub": ub} if ub else {})}, photo=True
        )
        if last["error"]:
            continue
        if not A.neighbour:
            break
        last["pair"] = pair()
        print("    рядом с соседом:\n      " + "\n      ".join(last["pair"]), flush=True)
        if "ОШИБКА" not in " ".join(last["pair"]):
            break
    print(
        "\n| Вариант | Чтение 100 / 500 / 2500, с | Письмо, ток/с | Черновики, % | Обычный вопрос, с | Модель / свободно, МиБ | Ошибка |\n|---|---|---|---|---|---|---|"
    )
    for r in RES:
        print(
            "| %s | %s | %s | %s | %s | %s / %s | %s |"
            % (
                r["name"],
                " / ".join(str(r["read"].get(n, "-")) for n in (100, 500, 2500)),
                r.get("write", "-"),
                r.get("mtp", "-"),
                r.get("total", "-"),
                r.get("qwen_mib", "-"),
                r.get("free_mib", "-"),
                (r["error"] or "нет")[:120],
            )
        )
    for r in (base, last):
        if "photo" in r:
            print(
                "\nФото, %s: первое слово через %s с, всё за %s с.\n%s"
                % (r["name"], r["photo"]["first_s"], r["photo"]["all_s"], r["photo"]["answer"])
            )
    final = change(BASE, last["new"])
    print("\nЛУЧШИЙ ВАРИАНТ: %s\nЧто изменилось: %s\n\nСтроки для [Service]:" % (last["name"], show(last["new"])))
    for k, v in extra(final).items():
        print("Environment=%s=%s" % (k, v))
    print("ExecStart=" + shlex.join(final) + "\n")
    print("Обычный вопрос (прочитать 100 токенов и написать 200): было %s с, стало %s с" % (base["total"], last.get("total")))
finally:
    json.dump(RES, open(OUT, "w"), ensure_ascii=False, indent=1)
    stop()
    if A.pid:
        subprocess.Popen(BASE, env=ENV, cwd=CWD, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    else:
        subprocess.run(["systemctl", "start", A.unit])
    for _ in range(300):
        try:
            ask(PORT, "/health", timeout=3)
            print("\nСервис снова работает с прежними настройками.")
            break
        except Exception:
            time.sleep(1)
    else:
        print("\nВНИМАНИЕ: сервис не ответил, проверь systemctl status " + A.unit)
