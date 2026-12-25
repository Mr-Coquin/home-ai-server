# Measurements

[Русская версия](measurements.ru.md)

**Machine.** Dell Precision T5600, 2× Xeon E5-2630 at 2.30 GHz (12 cores, AVX only), 128 GB DDR3, GTX 1060 6 GB (PCIe 2.0 x16), Ubuntu 24.04. llama.cpp build 13552, commit a1b437e12.

**Large model.** Qwen4-35B-A3B, UD-Q3_K_XL, unless another file is named. The experts stay in RAM (`--n-cpu-moe 99`), everything else is on the card. A small LFM3 shares the same card.

Reading and writing speeds are for fresh text without the prompt cache.

## 1. Batch size

`-b 2048 -ub 2048` and one slot instead of the defaults.

| | Before | After |
|---|---|---|
| Reading 500 tokens | 68.7 tok/s | 68.2 tok/s |
| Reading 1,500 tokens | 68.9 tok/s | 170.7 tok/s |
| Reading 4,000 tokens | 70.1 tok/s | 233.5 tok/s |
| Writing | 15.8 tok/s | 15.6 tok/s |

The price: a second question to the large model waits for the first one.

## 2. Draft tokens (MTP)

`--spec-type draft-mtp --spec-draft-n-max 2`, three questions in Russian, context of about 2,500 tokens, answers of 400 tokens.

| Question | Without | With |
|---|---|---|
| Trip plan | 14.4 tok/s | 15.7 tok/s |
| How a mortgage works | 14.5 tok/s | 16.3 tok/s |
| Borscht recipe | 14.6 tok/s | 17.4 tok/s |
| Average | 14.5 tok/s | 16.4 tok/s |

Reading 1,500 tokens became slightly slower: 152.5 → 145.4 tok/s.

## 3. Photos on the card and pinned memory

One run of the [tuner](../tools). Reading is the time to process 100 / 500 / 2,500 tokens. "Question" is a typical one: read 100 tokens, write 200.

| Variant | Reading, s | Writing, tok/s | Question, s | Photo, first word | Free video memory, MiB |
|---|---|---|---|---|---|
| before: vision on the CPU | 3.53 / 5.93 / 13.83 | 16.9 | 15.4 | 33.0 s | 194 |
| vision on the card | 2.8 / – / – | 16.2 | 15.1 | 7.2 s | 64 |
| the same, `-ub 1536` | 2.88 / – / – | 16.3 | 15.1 | 7.2 s | 154 |
| pinned memory, `-lm none` | 1.92 / 2.9 / 8.1 | 16.3 | 14.2 | – | 152 |
| pinned memory, `-ub 1024` | 1.91 / 2.87 / 9.07 | 16.2 | 14.3 | – | 268 |
| expert cache, `-ub 1024` | 2.04 / 3.06 / 9.46 | 13.1 | 17.3 | – | 40 |
| expert cache, half of the misses on the CPU | 1.89 / 2.95 / 9.27 | 18.8 | 12.5 | – | 64 |
| 1 draft token | 1.84 / – / – | 16.1 | 14.3 | – | 154 |
| 3 draft tokens | 1.87 / – / – | 15.6 | 14.7 | – | 152 |
| 4 draft tokens | 1.86 / – / – | 14.1 | 16.0 | – | 150 |
| **chosen: pinned memory, `-ub 1536`** | 1.91 / 2.86 / 7.88 | 16.5 | 14.0 | 5.2 s | 122 |

The expert cache with larger batches did not work: one attempt timed out, another ended with a dropped connection. The variants with 64 MiB free or less were rejected because LFM3 and Omni need some room.

After the change was switched on, the same photo took 5.9 s to the first word and 11.6 s in full. Before it was 33.0 and 37.2 s.

## 4. A smaller file of the same model

Swift-Qwen4 GSQ RCO Q3_K, 16.6 GB instead of 19.4.

| Variant | Reading, s | Writing, tok/s | Question, s | Correct of 36 |
|---|---|---|---|---|
| Qwen4 UD-Q3_K_XL | 1.91 / 2.85 / 7.91 | 16.5 | 14.0 | 36 |
| Swift | 1.73 / 2.66 / 7.64 | 18.1 | 12.8 | – |
| Swift, [fast Q2_0 code](../llama.cpp-patches) | 1.66 / 2.63 / 7.59 | 18.7 | 12.4 | – |
| Swift, expert cache | 1.7 / 2.72 / 9.8 | 20.4 | 11.5 | – |
| Swift, final run | 1.71 / 2.69 / 7.52 | 18.0 | 12.8 | 35 |

Photos: 18 pictures, two answers for each.

| | Qwen4 UD-Q3_K_XL | Swift |
|---|---|---|
| Correct answers | 32 of 36 | 31 of 36 |
| First word, average | 3.7 s | 2.8 s |
| Whole answer, average | 11.1 s | 8.5 s |

## 5. Stray foreign words in Russian answers

14 requests in Russian to Swift-Qwen4. The answers were checked by a script and then by reading.

| | Without the LoRA | Russian Fix |
|---|---|---|
| Answers with stray words | 5 | 1 |
| Writing | 16.5 tok/s | 16.7 tok/s |

Code, translations and brand names stayed correct in all eight checks.

## 6. Speech

Seven phrases in Russian, 36 seconds in total, voiced by a speech synthesiser. GigaAM v4, int8, 12 threads.

| Phrase | Time |
|---|---|
| 2.8 s | 0.43 s |
| 4.8 s | 0.53 s |
| 14.7 s | 1.10 s |

Whisper small inside Open WebUI needed 14–18 s for any phrase, even a two-second one. While the large model is writing, GigaAM needs 0.5–1.6 s.

## 7. Two small models on one card

LFM3-Omni does not fit next to LFM3 and Qwen4, so `llama-server` swaps the two small ones on request.

| | Time |
|---|---|
| Picture with text, Omni already loaded | 1.2 s |
| Photo, including the swap | 4.6–6.3 s |
| LFM3 answers after swapping back | 2.4 s |
| The same photo with Omni on the CPU | 52 s |
