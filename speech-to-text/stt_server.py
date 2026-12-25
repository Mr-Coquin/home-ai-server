#!/usr/bin/env python3
"""Распознавание русской и английской речи, GigaAM v4. Адреса как у OpenAI: POST /v1/audio/transcriptions.
Считает на процессоре, слушает только 127.0.0.1. Звук и текст не сохраняет, в журнал пишет только длительность и время.
Настройки: STT_DIR папка моделей, STT_QUANT int8 или пусто (полная точность), STT_THREADS потоки, STT_PORT порт."""

import io, logging, os, threading, time

import av
import numpy as np
import onnx_asr
import onnxruntime as rt
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse

DIR = os.environ.get("STT_DIR", "/srv/stt/models")
QUANT = os.environ.get("STT_QUANT", "int8") or None
THREADS = int(os.environ.get("STT_THREADS", "12"))
PORT = int(os.environ.get("STT_PORT", "8084"))
RATE, WHOLE, MAX_MB = 16000, 25, 500  # до 25 секунд распознаём целиком, длиннее режем по паузам

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("stt")
app = FastAPI(title="GigaAM v4")
lock = threading.Lock()


def options(n):
    o = rt.SessionOptions()
    o.intra_op_num_threads, o.inter_op_num_threads = n, 1
    return o


t0 = time.time()
model = onnx_asr.load_model(
    "gigaam-v4-e2e-rnnt",
    DIR + "/gigaam-v4-onnx",
    quantization=QUANT,
    sess_options=options(THREADS),
    providers=["CPUExecutionProvider"],
)
vad = onnx_asr.load_vad("gigaam-vad", DIR + "/gigaam-vad-onnx", sess_options=options(2), providers=["CPUExecutionProvider"])
by_pauses = model.with_vad(vad, max_speech_duration_s=20)
model.recognize(np.zeros(RATE * 5, np.float32), sample_rate=RATE)  # прогрев
log.info("GigaAM v4 готова за %.1f с, вариант %s, потоков %d", time.time() - t0, QUANT or "полный", THREADS)


def samples(data):
    "любой формат, который пришлёт браузер или телефон, в моно 16 кГц"
    out = []
    with av.open(io.BytesIO(data)) as f:
        if not f.streams.audio:
            raise ValueError("в файле нет звука")
        conv = av.AudioResampler(format="flt", layout="mono", rate=RATE)
        for frame in f.decode(audio=0):
            out += [x.to_ndarray().ravel() for x in conv.resample(frame)]
        out += [x.to_ndarray().ravel() for x in conv.resample(None)]
    return np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32)


def recognize(x):
    "куски [начало, конец, текст]; замок берём на каждый кусок, чтобы длинная запись не держала микрофон"
    if len(x) < RATE // 10:
        return []
    if len(x) <= WHOLE * RATE:
        with lock:
            return [(0.0, len(x) / RATE, model.recognize(x, sample_rate=RATE).strip())]
    out, it = [], iter(by_pauses.recognize(x, sample_rate=RATE, batch_size=1))
    while True:
        with lock:
            s = next(it, None)
        if s is None:
            return out
        out.append((s.start, s.end, s.text.strip()))
        time.sleep(0.01)  # пропускаем вперёд тех, кто ждёт


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/v1/models")
def models():
    return {"object": "list", "data": [{"id": "gigaam-v4", "object": "model", "owned_by": "ai-sage"}]}


@app.post("/v1/audio/transcriptions")
def transcriptions(
    file: UploadFile = File(...), model: str = Form("gigaam-v4"), language: str = Form(""), response_format: str = Form("json")
):
    data = file.file.read(MAX_MB * 1024 * 1024 + 1)
    if len(data) > MAX_MB * 1024 * 1024:
        raise HTTPException(413, "Файл больше %d МБ" % MAX_MB)
    t = time.time()
    try:
        x = samples(data)
    except Exception as e:
        raise HTTPException(400, "Не удалось прочитать звук: %s" % e)
    parts = [p for p in recognize(x) if p[2]]
    t, sec, text = time.time() - t, len(x) / RATE, " ".join(p[2] for p in parts)
    log.info("%.1f с звука за %.2f с, знаков %d", sec, t, len(text))
    if response_format == "text":
        return PlainTextResponse(text)
    if response_format == "verbose_json":
        return {
            "task": "transcribe",
            "language": language or "ru",
            "duration": round(sec, 2),
            "seconds": round(t, 2),
            "text": text,
            "segments": [{"id": i, "start": round(a, 2), "end": round(b, 2), "text": s} for i, (a, b, s) in enumerate(parts)],
        }
    return {"text": text}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False)
