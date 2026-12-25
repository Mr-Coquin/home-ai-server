# Two small llama.cpp patches for old hardware

[Русская версия](README.ru.md)

Made for llama.cpp build 13552 (commit a1b437e12). On 25 December 2026 both still applied to master.

```
cd llama.cpp
git apply /path/to/mtmd-weights-in-ram.patch
git apply /path/to/ggml-cpu-q2_0-avx.patch
cmake --build build --target llama-server
```

## mtmd-weights-in-ram.patch

**Problem.** The language model fills a 6 GB card, and the vision encoder needs another 0.9 GB. With `--no-mmproj-offload` everything about the picture is computed on the CPU. On two Xeon E5-2630 that took 33 seconds per photo.

**What it does.** With `MTMD_WEIGHTS_IN_RAM=1` the vision weights are placed in pinned host memory. The scheduler copies them to the card while a picture is encoded, and the card does the maths. Free video memory went from 194 to 64 MiB, so the encoder takes about 130 MiB. Without the variable nothing changes.

**Result.** First word of the answer after 7.2 s instead of 33.0. Together with `-lm none`, after 5.2 s.

```
MTMD_WEIGHTS_IN_RAM=1 llama-server -m model.gguf --mmproj mmproj-Q8_0.gguf ...
```

Do not pass `--no-mmproj-offload`. We used a Q8_0 vision file. Many GGUF repositories have one, and `mmproj_to_q8.c` makes it from a BF16 or F32 file:

```
gcc -O2 -o mmproj_to_q8 mmproj_to_q8.c -lm
./mmproj_to_q8 mmproj-BF16.gguf mmproj-Q8_0.gguf
```

Two draft pull requests in llama.cpp solve the same problem in other ways: [#28320](https://github.com/ggml-org/llama.cpp/pull/28320) borrows idle compute buffers, [#28346](https://github.com/ggml-org/llama.cpp/pull/28346) moves the draft model out for a while.

## ggml-cpu-q2_0-avx.patch

**Problem.** llama.cpp has fast code for Q2_0 weights on x86 processors with AVX2 or newer. Processors with AVX only (Sandy Bridge and Ivy Bridge, for example Xeon E5 v1 and v2) use the generic C version.

**What it does.** Adds an AVX version of `ggml_vec_dot_q2_0_q8_0` with 128-bit integer maths.

**Result.** Measured with llama.cpp's own `test-quantize-perf`, in a build limited to AVX, on a newer Xeon at 2.30 GHz. Lowest number of cycles per 32 values over five runs:

| Data size | Generic | AVX | Faster |
|---|---|---|---|
| 4,096 values | 24.3 | 4.3 | 5.7× |
| 65,536 values | 24.3 | 4.2 | 5.8× |
| 655,360 values | 24.4 | 4.1 | 5.9× |
| 65,536,000 values (from RAM) | 42.0 | 12.7 | 3.3× |

`test-quantize-fns` passes.

On our server only some of the weights are Q2_0 and the graphics card does most of the work. There writing went from 18.1 to 18.7 tok/s, which is close to the measuring error. The patch should matter more where a Q2_0 model runs on the CPU alone. We have not measured that.

To repeat the measurement:

```
cmake -B build-avx -DGGML_NATIVE=OFF -DGGML_AVX=ON -DGGML_AVX2=OFF -DGGML_FMA=OFF -DGGML_F16C=OFF -DGGML_BMI2=OFF
cmake --build build-avx --target test-quantize-perf test-quantize-fns
build-avx/bin/test-quantize-fns
build-avx/bin/test-quantize-perf --type q2_0 --op vec_dot_q -4 -i 300
```

## Before proposing them upstream

The code was written by an AI agent (Claude). llama.cpp has its own rules for such contributions: see AGENTS.md and CONTRIBUTING.md in its repository.
