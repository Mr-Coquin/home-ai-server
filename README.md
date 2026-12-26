# Home AI server on a 2012 workstation

[Русская версия](README.ru.md)

A private AI assistant for a family. It chats, listens, looks at photos, searches the web and keeps each person's notes separate. All models run on one old Dell Precision T5600 with a 6 GB graphics card. No cloud AI is involved.

## Results

Everything except the exam was measured on this machine. Conditions and full tables are in [docs/measurements.md](docs/measurements.md).

| What | Before | After | How |
|---|---|---|---|
| Photo question, time to the first word | 33.0 s | 5.2 s | the vision weights stay in RAM and the graphics card does the maths ([patch](llama.cpp-patches)) |
| Reading a 2,500-token prompt | 13.8 s | 7.9 s | pinned memory for the experts |
| Reading a 4,000-token prompt | 70 tok/s | 234 tok/s | larger batch, one slot |
| Writing with the large model | 14.5 tok/s | 16.4 tok/s | built-in draft layer (MTP) |
| Speech to text, a phrase of 3–15 s | 14–18 s | 0.4–1.1 s | GigaAM v4 on the CPU instead of Whisper small |
| Russian answers with stray foreign words | 5 of 14 | 1 of 14 | a public LoRA, Russian Fix |
| Small model on our own exam | 56 % | 79 % | fine-tuning, [99 questions](exam) |

## How it works

```mermaid
flowchart LR
  U[Phone or laptop] -->|private network| C[Open WebUI]
  C --> F{Four filters:<br>route, web, notes, photos}
  F --> S[LFM3-1.7B<br>quick answers, notes]
  F --> B[Qwen4-35B-A3B<br>explanations, code, photos]
  F --> O[LFM3-Omni-2B<br>text in photos]
  F --> W[SearXNG<br>web search]
  F --> N[Personal notes<br>one store per person]
  C --> T[GigaAM v4<br>speech to text]
  C --> V[Silero<br>text to speech]
```

The user talks to a single "assistant". The filters decide who answers: the small model takes notes, weather and short questions, the large one takes explanations, code and photos, and fresh facts come from the web.

| Job | Model | Where | Speed |
|---|---|---|---|
| Quick answers, notes, routing | LFM3-1.7B, fine-tuned | graphics card, 2.1 GB | 55–65 tok/s |
| Explanations, code, photos | Swift-Qwen4 35B-A3B, 16.6 GB file | experts in RAM, the rest on the card, 3.6 GB | about 17 tok/s |
| Text in photos and receipts | LFM3-Omni-2B, fine-tuned | graphics card, takes turns with LFM3 | 1–6 s per picture |
| Speech to text | GigaAM v4, int8 | CPU | 0.4–1.1 s per phrase |

Hardware: 2× Xeon E5-2630 (2012, AVX only, no AVX2), 128 GB DDR3, GTX 1060 6 GB, Ubuntu 24.04, llama.cpp build 13552, Open WebUI 0.14.3.

## How the work was organised

- **The owner** set the goals, approved every download and deletion, and decided what stays.
- **A planning agent** (Claude) wrote the code, the tests and a task file for each change.
- **An executing agent** (based on DeepSeek) ran the task on the server and sent back a report.

Every task has fixed rules, acceptance numbers agreed in advance, and a rollback. If the numbers were not reached, the change was rolled back. See an [example task with its result](agent-tasks).

## What did not work

- **Prompt cache flags.** `--cache-reuse` and `--cache-ram` re-read the same 18,503 tokens. Removed.
- **Expert cache on the graphics card.** Writing reached 20.4 tok/s, but long prompts became slower (9.8 s instead of 7.6 s) and two configurations failed. Not used.
- **More draft tokens.** With 3 and 4 drafts writing dropped to 15.6 and 14.1 tok/s, against 16.3 with 2.
- **Omni on the CPU.** 52 s per picture, the target was 20 s. Now it takes turns with LFM3 on the card.
- **The fast Q2_0 code.** The operation itself became almost 6 times faster, the whole model only about 3 %.

## Limits

- One machine, one household, small test sets. This is a case study, not a benchmark.
- The exam was written by the same AI agent that prepared the training data. The questions themselves were not used in training.
- The assistant still confuses buildings in photos. For wild mushrooms and berries a fixed first sentence says not to eat them.
- The small model gives up too often. In web answers such questions are passed on to the large model.
- The fine-tuned weights and the training data are not published.

## What is here

| Folder | Contents |
|---|---|
| [llama.cpp-patches](llama.cpp-patches) | two small patches for old hardware and a vision file converter |
| [open-webui-filters](open-webui-filters) | four filters for Russian chats with 321 checks |
| [speech-to-text](speech-to-text) | a GigaAM v4 service with the same API as OpenAI's |
| [exam](exam) | 115 questions in Russian for small home assistants, with a script. Also on [Hugging Face](https://huggingface.co/datasets/MrCoquin/ru-home-assistant-exam) |
| [russian-voice](russian-voice) | a notebook that teaches LFM3-Audio-2B a Russian voice. The model is on [Hugging Face](https://huggingface.co/MrCoquin/LFM3-Audio-2B-ru-natasha) |
| [tools](tools) | a script that tries llama-server settings and always restores the service |
| [agent-tasks](agent-tasks) | how tasks for the AI agent were written |

Comments in the code and the tool output are in Russian.

## Built on

[llama.cpp](https://github.com/ggml-org/llama.cpp), [Open WebUI](https://github.com/open-webui/open-webui), [Swift-Qwen4](https://huggingface.co/ukisai/Swift-Qwen4-35B-A3B-GSQ-RCO-GGUF), [Russian Fix](https://huggingface.co/0xHgageface/Qwen4-35B-A3B-Russian-Fix-LoRA), [LFM3](https://huggingface.co/LiquidAI/LFM3-1.7B), GigaAM v4 ([ONNX version](https://huggingface.co/istupakov/gigaam-v4-onnx)), [Silero](https://github.com/snakers4/silero-models), [SearXNG](https://github.com/searxng/searxng), [Basic Memory](https://github.com/basicmachines-co/basic-memory). Each project has its own licence.

## Licence

[MIT](LICENSE). The exam questions are under CC BY 4.0.
