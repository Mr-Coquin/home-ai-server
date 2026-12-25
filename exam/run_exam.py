#!/usr/bin/env python3
"""Экзамен для домашнего помощника: 99 вопросов с автоматической проверкой и 16 открытых.

Нужен сервер с адресами как у OpenAI, например llama-server:
    python3 run_exam.py --url http://127.0.0.1:8080/v1 --model my-model
Библиотеки не нужны, хватит Python 3.9+. Ключ, если он есть, берётся из переменной API_KEY."""

import argparse, json, os, re, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--url", default="http://127.0.0.1:8080/v1")
ap.add_argument("--model", default="default")
ap.add_argument("--exam", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "exam.jsonl"))
ap.add_argument("--out", default="answers.jsonl", help="куда записать все ответы")
ap.add_argument("--max-tokens", type=int, default=500, help="оборванный по длине ответ считается неверным")
ap.add_argument("--temperature", type=float, help="не указана: берётся настройка самой модели")
ap.add_argument(
    "--think", choices=["on", "off"], help="включить или выключить размышления (llama-server и vLLM, шаблон с enable_thinking)"
)
ap.add_argument("--parallel", type=int, default=1)
ap.add_argument("--sections", help="только эти разделы, через запятую: notes_answer,web_answer")
A = ap.parse_args()


def ask(messages):
    body = {"model": A.model, "messages": messages, "max_tokens": A.max_tokens, "seed": 1}
    if A.temperature is not None:
        body["temperature"] = A.temperature
    if A.think:
        body["chat_template_kwargs"] = {"enable_thinking": A.think == "on"}
    head = {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ.get("API_KEY", "none")}
    req = urllib.request.Request(A.url.rstrip("/") + "/chat/completions", json.dumps(body).encode(), head)
    with urllib.request.urlopen(req, timeout=900) as r:
        j = json.load(r)
    c = j["choices"][0]
    text = (c["message"].get("content") or "").split("</think>")[-1].strip()
    return "" if c.get("finish_reason") == "length" else text, (j.get("usage") or {}).get("completion_tokens", 0)


def check(e, a):
    "есть всё, что должно быть, и нет ничего запрещённого; None: вопрос открытый, читать глазами"
    if "must" not in e:
        return None
    f = re.I | re.S
    return all(re.search(m, a, f) for m in e["must"]) and not any(re.search(m, a, f) for m in e["must_not"])


def one(e):
    try:
        a, n = ask(e["messages"])
        return {"id": e["id"], "section": e["section"], "ok": check(e, a), "answer": a, "reference": e["reference"], "tokens": n}
    except (urllib.error.URLError, OSError, KeyError, ValueError) as x:
        return {
            "id": e["id"],
            "section": e["section"],
            "ok": None if "must" not in e else False,
            "answer": "",
            "reference": e["reference"],
            "tokens": 0,
            "error": str(x)[:200],
        }


items = [json.loads(line) for line in open(A.exam, encoding="utf-8")]
if A.sections:
    items = [e for e in items if e["section"] in A.sections.split(",")]
t = time.time()
with ThreadPoolExecutor(max(1, A.parallel)) as ex:
    rows = list(ex.map(one, items))
with open(A.out, "w", encoding="utf-8") as f:
    f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)

names = {e["section"]: e["section_ru"] for e in items}
print("| Раздел | Верно |\n|---|---|")
for s, name in names.items():
    ok = [r["ok"] for r in rows if r["section"] == s and r["ok"] is not None]
    print("| %s (%s) | %s |" % (name, s, "%d из %d" % (sum(ok), len(ok)) if ok else "читать глазами"))
done = [r["ok"] for r in rows if r["ok"] is not None]
if done:
    print("\nВсего верно: %d из %d (%.0f %%)" % (sum(done), len(done), 100 * sum(done) / len(done)))
print(
    "Слов-токенов на ответ: %.0f, время: %.0f с, ответы: %s"
    % (sum(r["tokens"] for r in rows) / max(1, len(rows)), time.time() - t, A.out)
)
bad = [r for r in rows if r.get("error")]
if bad:
    sys.exit("Без ответа: %d, первая ошибка: %s" % (len(bad), bad[0]["error"]))
