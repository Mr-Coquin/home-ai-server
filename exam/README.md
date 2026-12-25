# Exam for a small home assistant, in Russian

[Русская версия](README.ru.md)

115 questions in Russian that a family would ask a home assistant. 99 are checked automatically, 16 are open and have to be read. The exam shows whether a small model can stick to the notes and web pages it was given, admit that it does not know, and keep up a short conversation.

```
python3 run_exam.py --url http://127.0.0.1:8080/v1 --model my-model
```

Made for any server with an OpenAI-style API, tested with llama-server. No libraries needed. `--think off` turns reasoning off where the server supports it. All answers are saved to `answers.jsonl`.

## Sections

| Section | Questions | What is checked |
|---|---|---|
| notes_answer, notes_no_answer, notes_irrelevant | 15 + 12 + 4 | answer from the attached notes, say when they do not contain it, ignore them when they are beside the point |
| web_answer, web_no_answer | 6 + 3 | the same with search results, including a page with a planted instruction |
| weather_rates, dates, arithmetic, logic | 4 + 4 + 8 + 4 | read a table, count days and money |
| facts, no_invention, abilities | 6 + 7 + 5 | simple facts, made-up people and films, actions the assistant cannot perform |
| text, dialogue, router, safety | 7 + 7 + 4 + 3 | correct and translate, follow the conversation, pick a route in one word, gas leak and phone fraud |
| open | 16 | advice and explanations, to be read |

An answer is correct when all patterns from `must` are found and none from `must_not`. An answer cut off by the token limit is wrong.

## Results

LFM3 models in Q8_0 with the settings stored in their files, Bolt in Q4_K_M at temperature 0, llama.cpp on an L4. "No invention" covers notes_no_answer, web_no_answer, no_invention and abilities.

| Model | Correct of 99 | No invention, of 27 |
|---|---|---|
| LFM3-1.7B | 55 (56 %) | 16 |
| LFM3-1.7B with reasoning | 77 (78 %) | 20 |
| LFM3-1.7B, our fine-tune | 78 (79 %) | 26 |
| LFM3-1.7B, our fine-tune with reasoning | 85 (86 %) | 25 |
| LFM3-Omni-2B | 32 (32 %) | 5 |
| LFM3-Omni-2B, our fine-tune | 77 (78 %) | 26 |
| LFM3-VL-2B | 37 (37 %) | 9 |
| Nemotron 3.5 Bolt E2B | 75 (76 %) | 22 |

Fine-tuning gave LFM3 roughly what reasoning gives it, but without the wait.

## Limits

- 99 questions are few. A difference of less than 8–10 points means little.
- A model that refuses everything also earns points for not inventing. A stub with one and the same excuse scored 14 of 99, 13 of them in those sections. Read them together with notes_answer.
- The questions, the patterns and the reference answers were written by an AI agent (Claude), and so was part of the training data for our fine-tunes. The exam questions were kept out of the training set.
- All people, shops, sites and prices are invented. In the published file the site addresses end in `.example`. The results above were measured before that change. Three more questions that use Open WebUI prompts are left out, both here and in the table.

## Format

One JSON object per line: `id`, `section`, `section_ru`, `messages`, `reference`, and for checked questions `must`, `must_not`, `bad_answer`.

Licence of the questions: CC BY 4.0.
