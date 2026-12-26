# A Russian voice for LFM3-Audio-2B

[Русская версия](README.ru.md)

A Colab notebook that teaches [LFM3-Audio-2B](https://huggingface.co/LiquidAI/LFM3-Audio-2B) to speak in the voice of a Russian speaker. The result, with samples to listen to, is on Hugging Face: [LFM3-Audio-2B-ru-natasha](https://huggingface.co/MrCoquin/LFM3-Audio-2B-ru-natasha).

## Results

40 sentences that were in neither training nor model selection. GigaAM v4 transcribed the speech, and ECAPA compared the voice with the speaker (1.0 means identical).

| | Wrong words | Wrong letters | Voice similarity |
|---|---|---|---|
| LFM3-Audio-2B asked for Russian | 9.0 % | 3.4 % | 0.41 |
| after training | 6.2 % | 2.3 % | 0.65 |
| the speaker herself, through the codec | 3.8 % | 0.7 % | 0.71 |

Russian is not in the original model's list of speech languages, but it can already read it. Training gave it a Russian speaker's voice, fewer mistakes and stress marks: `зам+ок` and `з+амок` are read differently.

The test is small, and its sentences come from the same recordings as the training set. Other texts may give more errors.

## Run it

Open `lfm3_audio_russian_voice.ipynb` in Colab, choose an L4 or A100 GPU and run all cells. It took about 3 hours on an L4 and used 14 GB of its memory. Every step is saved to Google Drive, so an interrupted run continues where it stopped. The comments and messages are in Russian.

## How it works

1. Two open sets of recordings are turned into speech codes: SOVA Natasha (8.9 hours) and CSS10 Russian (18.6 hours). Some neighbouring sentences are joined so that the voice can read a paragraph.
2. LoRA of rank 64 is trained on the language model and the depth decoder, as in [Liquid's voice recipe](https://docs.liquid.ai/lfm/fine-tuning/model-type/audio-new-voice): three passes over both speakers, then five over Natasha alone.
3. Five saved passes and four sampling settings are compared on 28 separate sentences, and the best is checked on 40 others.
4. The merged model is loaded from disk like any other and has to read a phrase that speech recognition understands. Only then is it uploaded.

## A trap with merged weights

With transformers 5.24.1 the merged model produced unintelligible speech. `save_pretrained` wrote one weight under a wrong name: the rename rule `^mask_embedding$` came back as `mask_embedding$`. On loading, that weight was replaced with random numbers, and the only sign was a line in the load report. The function `names` in the notebook restores the name, puts back shared weights that were saved only once and compares all names with the original file.

## Data and licences

- SOVA Dataset (TTS Natasha) by Virtual Assistant, LLC, [CC BY 4.0](https://habr.com/ru/company/ashmanov_net/blog/528296/)
- CSS10 Russian, public domain LibriVox recordings
- The model stays under the LFM Open License v1.0, like LFM3-Audio-2B. The notebook is under this repository's MIT licence

The speech is synthetic. Say so when you publish it, and do not use it to pass for a real person.
