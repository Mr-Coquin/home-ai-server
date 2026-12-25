// Converts the vision file of a llama.cpp model (mmproj) from BF16/F32 to Q8_0. Matrices whose rows are not a multiple of 32 become F32.
// The source file is only read. No dependencies.
// Build: gcc -O2 -o mmproj_to_q8 mmproj_to_q8.c -lm     Run: ./mmproj_to_q8 source.gguf target.gguf
// SPDX-License-Identifier: MIT
#define _FILE_OFFSET_BITS 64
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

enum { F32 = 0, F16 = 1, Q8 = 8, BF16 = 30 };
typedef struct { char *name; uint64_t nlen, ne[4], off, size, newoff, newsize; uint32_t nd, type, newtype; } tensor;

static FILE *in, *out;
static void die(const char *s) { fprintf(stderr, "%s\n", s); exit(1); }
static void rd(void *p, size_t n) { if (fread(p, 1, n, in) != n) die("The source file is truncated"); }
static void wr(const void *p, size_t n) { if (fwrite(p, 1, n, out) != n) die("Write failed, is the disk full?"); }
static uint32_t r32(void) { uint32_t v; rd(&v, 4); return v; }
static uint64_t r64(void) { uint64_t v; rd(&v, 8); return v; }
static uint64_t up(uint64_t x, uint64_t a) { return (x + a - 1) / a * a; }

static void skip(uint32_t t) {
    static const int size[] = {1, 1, 2, 2, 4, 4, 4, 1, 0, 0, 8, 8, 8};
    if (t == 8) { uint64_t n = r64(); fseeko(in, n, SEEK_CUR); }
    else if (t == 9) { uint32_t e = r32(); uint64_t n = r64(); while (n--) skip(e); }
    else if (t < 13) fseeko(in, size[t], SEEK_CUR);
    else die("Unknown type in the header");
}

int main(int argc, char **argv) {
    struct stat st;
    if (argc != 3) die("Usage: mmproj_to_q8 source.gguf target.gguf");
    if (!stat(argv[2], &st)) die("The target file already exists, nothing done");
    if (!(in = fopen(argv[1], "rb"))) die("Cannot open the source file");
    char magic[4]; rd(magic, 4);
    if (memcmp(magic, "GGUF", 4)) die("Not a GGUF file");
    uint32_t ver = r32(); uint64_t nt = r64(), nkv = r64(), align = 32;
    off_t kv0 = ftello(in), ftype = 0;
    int clip = 0;
    for (uint64_t i = 0; i < nkv; i++) {
        uint64_t n = r64(); char *k = calloc(n + 1, 1); rd(k, n);
        uint32_t t = r32(); off_t v = ftello(in);
        if (!strcmp(k, "general.alignment")) { align = r32(); fseeko(in, v, SEEK_SET); }
        if (!strcmp(k, "general.file_type") && t == 4) ftype = v;
        if (!strcmp(k, "general.architecture")) { uint64_t m = r64(); char a[8] = {0}; if (m == 4) rd(a, 4); clip = !strcmp(a, "clip"); fseeko(in, v, SEEK_SET); }
        skip(t); free(k);
    }
    if (!clip) die("Expected an mmproj file (clip architecture)");
    off_t kv1 = ftello(in);
    tensor *T = calloc(nt, sizeof *T);
    uint64_t pos = 0; int nq = 0, nf = 0;
    for (uint64_t i = 0; i < nt; i++) {
        tensor *t = T + i;
        t->nlen = r64(); t->name = calloc(t->nlen + 1, 1); rd(t->name, t->nlen);
        t->nd = r32(); uint64_t n = 1;
        for (uint32_t d = 0; d < t->nd; d++) n *= t->ne[d] = r64();
        t->type = t->newtype = r32(); t->off = r64();
        if (t->type != F32 && t->type != F16 && t->type != BF16) die("The file already has quantized weights");
        t->size = t->newsize = n * (t->type == F32 ? 4 : 2);
        // only the large layer matrices are quantized; norms, positions and the patch embedding stay exact
        size_t l = t->nlen;
        int weight = l > 7 && !strcmp(t->name + l - 7, ".weight") && !strstr(t->name, "embd") && !strstr(t->name, "norm");
        if (t->nd == 2 && weight && t->ne[0] % 32 == 0 && t->type != F16) { t->newtype = Q8; t->newsize = n / 32 * 34; nq++; }
        else if (t->nd == 2 && weight && t->type == BF16) { t->newtype = F32; t->newsize = n * 4; nf++; }
        t->newoff = pos; pos = up(pos + t->newsize, align);
    }
    off_t base = up(ftello(in), align);
    if (!nq) die("Nothing to quantize");
    char tmp[4096]; snprintf(tmp, sizeof tmp, "%s.part", argv[2]);
    if (!(out = fopen(tmp, "wb"))) die("Cannot create the target file");
    wr("GGUF", 4); wr(&ver, 4); wr(&nt, 8); wr(&nkv, 8);
    fseeko(in, kv0, SEEK_SET);
    for (off_t p = kv0; p < kv1; p++) { int c = fgetc(in); if (ftype && p >= ftype && p < ftype + 4) c = p == ftype ? 7 : 0; fputc(c, out); }
    for (uint64_t i = 0; i < nt; i++) {
        tensor *t = T + i;
        wr(&t->nlen, 8); wr(t->name, t->nlen); wr(&t->nd, 4); wr(t->ne, 8 * t->nd); wr(&t->newtype, 4); wr(&t->newoff, 8);
    }
    static const char zero[4096];
    wr(zero, up(ftello(out), align) - ftello(out));
    off_t data = ftello(out);
    for (uint64_t i = 0; i < nt; i++) {
        tensor *t = T + i;
        fseeko(in, base + t->off, SEEK_SET);
        if (t->newtype == t->type) {
            char buf[65536];
            for (uint64_t left = t->size; left;) { size_t n = left < sizeof buf ? left : sizeof buf; rd(buf, n); wr(buf, n); left -= n; }
        } else if (t->newtype == F32) {
            uint16_t h[4096]; uint32_t w[4096];
            for (uint64_t left = t->size; left;) { size_t n = left < sizeof h ? left : sizeof h; rd(h, n); for (size_t j = 0; j < n / 2; j++) w[j] = (uint32_t) h[j] << 16; wr(w, 2 * n); left -= n; }
        } else {
            size_t es = t->type == F32 ? 4 : 2; uint64_t nb = t->newsize / 34; char raw[128];
            while (nb--) {
                float x[32], amax = 0; rd(raw, 32 * es);
                for (int j = 0; j < 32; j++) {
                    if (es == 4) memcpy(x + j, raw + 4 * j, 4);
                    else { uint16_t h; memcpy(&h, raw + 2 * j, 2); uint32_t w = (uint32_t) h << 16; memcpy(x + j, &w, 4); }
                    if (fabsf(x[j]) > amax) amax = fabsf(x[j]);
                }
                float d = amax / 127.0f, id = d ? 1.0f / d : 0.0f; int8_t q[32];
                for (int j = 0; j < 32; j++) q[j] = (int8_t) roundf(x[j] * id);
                // the scale is stored as F16, rounded half to even
                uint32_t w; memcpy(&w, &d, 4); int e = (int) (w >> 23 & 255) - 112; uint32_t m = (w & 0x7fffff) | 0x800000; uint16_t h;
                if (!d) h = 0;
                else if (e >= 31) die("A weight is too large");
                else { int s = e > 0 ? 13 : 14 - e; if (s > 25) h = 0; else { uint32_t r = m >> s, rest = m & ((1u << s) - 1), half = 1u << (s - 1); r += rest > half || (rest == half && (r & 1)); h = e > 0 ? (uint16_t) (((e - 1) << 10) + r) : (uint16_t) r; } }
                wr(&h, 2); wr(q, 32);
            }
        }
        wr(zero, up(ftello(out) - data, align) - (ftello(out) - data));
    }
    if (fclose(out)) die("Cannot finish the target file");
    if (rename(tmp, argv[2])) die("Cannot rename the target file");
    stat(argv[2], &st);
    printf("Tensors: %llu, to Q8_0: %d, to F32: %d\nDone: %s, %lld bytes\n", (unsigned long long) nt, nq, nf, argv[2], (long long) st.st_size);
    return 0;
}
