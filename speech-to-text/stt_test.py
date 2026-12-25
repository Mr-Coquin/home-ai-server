#!/usr/bin/env python3
"""Проверка распознавания речи. Фразы озвучивает любой сервер речи с адресом как у OpenAI (у нас Silero), своих записей не нужно.
  python stt_test.py --pick   подобрать вариант и число потоков (служба не нужна)
  python stt_test.py          проверить работающую службу на порту 8084
Настройки: TTS_URL, TTS_KEY, STT_URL, STT_DIR"""

import difflib, json, os, re, statistics, sys, time, urllib.request, uuid

TTS = os.environ.get("TTS_URL", "http://127.0.0.1:8082/v1/audio/speech")
STT = os.environ.get("STT_URL", "http://127.0.0.1:8084/v1/audio/transcriptions")
DIR = os.environ.get("STT_DIR", "/srv/stt/models")
PHRASES = [
    "Привет! Какая завтра погода в Риге?",
    "Напомни купить молоко, хлеб и два килограмма яблок.",
    "Запомни, что встреча с врачом в четверг в пятнадцать тридцать.",
    "Найди в интернете расписание электричек до Юрмалы на субботу.",
    "Сколько будет триста сорок семь умножить на двенадцать?",
    "Расскажи коротко, чем местная модель отличается от облачной и что из этого лучше для дома.",
    "Сегодня мы съездили за город, погуляли по лесу, набрали грибов, а вечером сварили суп. Завтра утром нужно отвезти машину в сервис, потом забрать посылку на почте и успеть на занятия к шести вечера. Запиши это, пожалуйста, коротким списком.",
]


def speak(text):
    body = json.dumps({"model": "silero", "voice": "xenia", "input": text}).encode()
    r = urllib.request.Request(
        TTS, body, {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ.get("TTS_KEY", "local")}
    )
    return urllib.request.urlopen(r, timeout=120).read()


def ask(data):
    b = uuid.uuid4().hex
    body = b"".join(
        ('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (b, k, v)).encode()
        for k, v in (("model", "gigaam-v4"), ("response_format", "verbose_json"))
    )
    body += (
        ('--%s\r\nContent-Disposition: form-data; name="file"; filename="a.mp3"\r\nContent-Type: audio/mpeg\r\n\r\n' % b).encode()
        + data
        + ("\r\n--%s--\r\n" % b).encode()
    )
    t = time.time()
    r = urllib.request.urlopen(
        urllib.request.Request(STT, body, {"Content-Type": "multipart/form-data; boundary=" + b}), timeout=300
    )
    return json.load(r), time.time() - t


def words(s):
    return re.findall(r"[а-яa-z0-9]+", s.lower().replace("ё", "е"))


def wrong(a, b):
    m = difflib.SequenceMatcher(None, words(a), words(b), autojunk=False)
    return sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in m.get_opcodes() if op != "equal")


def pick():
    import io
    import av, numpy as np, onnx_asr, onnxruntime as rt

    clips = []
    for p in (PHRASES[0], PHRASES[5], PHRASES[6]):
        out = []
        with av.open(io.BytesIO(speak(p))) as f:
            conv = av.AudioResampler(format="flt", layout="mono", rate=16000)
            for fr in f.decode(audio=0):
                out += [x.to_ndarray().ravel() for x in conv.resample(fr)]
        clips.append(np.concatenate(out).astype(np.float32)[: 24 * 16000])
    print("Записи: " + ", ".join("%.1f с" % (len(c) / 16000) for c in clips))
    rows = []
    for quant, name in (("int8", "v4_rnnt_encoder.int8.onnx"), (None, "v4_rnnt_encoder.onnx")):
        if not os.path.exists(DIR + "/gigaam-v4-onnx/" + name):
            continue
        for n in (4, 6, 12, 24):
            o = rt.SessionOptions()
            o.intra_op_num_threads, o.inter_op_num_threads = n, 1
            m = onnx_asr.load_model(
                "gigaam-v4-e2e-rnnt",
                DIR + "/gigaam-v4-onnx",
                quantization=quant,
                sess_options=o,
                providers=["CPUExecutionProvider"],
            )
            for c in clips:
                m.recognize(c, sample_rate=16000)
            ts = []
            for c in clips:
                one = []
                for _ in range(3):
                    t = time.time()
                    text = m.recognize(c, sample_rate=16000)
                    one.append(time.time() - t)
                ts.append(statistics.median(one))
            rows.append((sum(ts), quant or "", n))
            print(
                "%-7s потоков %2d: %s с | %s" % (quant or "полный", n, " / ".join("%.2f" % x for x in ts), text[:60]), flush=True
            )
            del m
    best = min(rows)
    print("ЛУЧШЕ ВСЕГО: STT_QUANT=%s STT_THREADS=%d" % (best[1], best[2]))


def check():
    sound = spent = bad = total = 0
    for i, p in enumerate(PHRASES, 1):
        r, t = ask(speak(p))
        e, n = wrong(p, r["text"]), len(words(p))
        if i != 5:  # в пятой числа, они могут прийти цифрами
            bad, total = bad + e, total + n
        sound, spent = sound + r["duration"], spent + t
        print(
            "%d. звук %.1f с, ответ за %.2f с, ошибок %d из %d\n   сказано:    %s\n   распознано: %s"
            % (i, r["duration"], t, e, n, p, r["text"]),
            flush=True,
        )
    print("ИТОГ: %.0f с речи за %.1f с, ошибок в словах %d из %d (без пятой фразы)" % (sound, spent, bad, total))


pick() if "--pick" in sys.argv else check()
