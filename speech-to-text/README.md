# Распознавание русской речи на старом процессоре

*A small GigaAM v4 speech-to-text service for the CPU with the same API as OpenAI's. Notes are in Russian.*

Служба на GigaAM v4. Адрес как у OpenAI, `POST /v1/audio/transcriptions`, поэтому её понимает Open WebUI и другие программы. Видеокарта не нужна.

- Фраза в 3–5 секунд распознаётся за полсекунды, 15 секунд речи за 1,1 с. Замер на двух Xeon E5-2630 2012 года, 12 потоков.
- Памяти занимает около 390 МБ.
- До 25 секунд распознаёт целиком, длинные записи режет по паузам.
- Слушает только 127.0.0.1. Звук и текст не хранит, в журнал пишет только длительность и время.

## Установка

```
python3 -m venv venv
venv/bin/pip install -r requirements.txt
bash get_model.sh models            # 261 МБ с Hugging Face, с проверкой сумм
STT_DIR=models venv/bin/python stt_server.py
curl -s http://127.0.0.1:8084/health
curl -s -F file=@phrase.mp3 http://127.0.0.1:8084/v1/audio/transcriptions
```

Для постоянной работы есть `gigaam-stt.service`: поправьте в нём пользователя и папку.

Число потоков лучше измерить: `stt_test.py --pick` пробует 4, 6, 12 и 24. У нас быстрее всего 12, по числу настоящих ядер. Фразы для проверки озвучивает любой сервер речи, адрес задаётся в `TTS_URL`.

| Переменная | Что значит | Обычно |
|---|---|---|
| `STT_DIR` | папка с моделями | `/srv/stt/models` |
| `STT_QUANT` | `int8` или пусто, полная точность | `int8` |
| `STT_THREADS` | сколько потоков | `12` |
| `STT_PORT` | порт | `8084` |

## Что проверено

Семь фраз, 86 слов: пять отличий, и все они числа, записанные цифрами («15:30» вместо «пятнадцать тридцать»). Редкие слова и названия служба может записать с ошибкой.

Модель сделала команда [GigaAM](https://github.com/salute-developers/GigaAM), версия для ONNX: [istupakov/gigaam-v4-onnx](https://huggingface.co/istupakov/gigaam-v4-onnx). Похожие готовые серверы: [kreolsky/stt-api-server](https://github.com/kreolsky/stt-api-server), [mazixs/kamerton](https://github.com/mazixs/kamerton).
