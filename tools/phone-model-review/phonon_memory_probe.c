/* Native ASR process RSS/PSS, including repeated load/decode/unload cycles.
 * Speech output belongs under /tmp. No Python/GUI/decision model is loaded. */
#define _GNU_SOURCE
#include "phonon2.h"
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#ifdef __GLIBC__
#include <malloc.h>
#endif

static atomic_int sampling;
static long peak_rss, peak_pss, peak_rss_swap;
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }
static void memory(long *rss, long *pss, long *hwm, long *swap) {
    char line[256]; *rss = *pss = *hwm = *swap = 0;
    FILE *f = fopen("/proc/self/smaps_rollup", "r");
    if (f) { while (fgets(line, sizeof line, f)) {
        if (!strncmp(line, "Rss:", 4)) sscanf(line + 4, "%ld", rss);
        if (!strncmp(line, "Pss:", 4)) sscanf(line + 4, "%ld", pss);
    } fclose(f); }
    f = fopen("/proc/self/status", "r");
    if (f) { while (fgets(line, sizeof line, f)) {
        if (!strncmp(line, "VmHWM:", 6)) sscanf(line + 6, "%ld", hwm);
        if (!strncmp(line, "VmSwap:", 7)) sscanf(line + 7, "%ld", swap);
    } fclose(f); }
}
static void *sample(void *unused) {
    (void)unused;
    while (atomic_load(&sampling)) {
        long rss, pss, hwm, swap; memory(&rss, &pss, &hwm, &swap);
        if (rss > peak_rss) peak_rss = rss;
        if (pss > peak_pss) peak_pss = pss;
        if (rss + swap > peak_rss_swap) peak_rss_swap = rss + swap;
        usleep(10000);
    }
    return NULL;
}
static void phase(const char *name, int cycle, double elapsed) {
    long rss, pss, hwm, swap; memory(&rss, &pss, &hwm, &swap);
    printf("{\"phase\":\"%s\",\"cycle\":%d,\"seconds\":%.6f,\"rss_kib\":%ld,\"pss_kib\":%ld,\"hwm_kib\":%ld,\"swap_kib\":%ld}\n",
           name, cycle, elapsed, rss, pss, hwm, swap); fflush(stdout);
}
static char *read_file(const char *dir, const char *name, size_t *len) {
    char path[4096]; snprintf(path, sizeof path, "%s/%s", dir, name);
    FILE *f = fopen(path, "rb"); if (!f) return NULL;
    fseek(f, 0, SEEK_END); long bytes = ftell(f); rewind(f);
    char *data = malloc((size_t)bytes + 1);
    if (!data || fread(data, 1, bytes, f) != (size_t)bytes) { free(data); fclose(f); return NULL; }
    data[bytes] = 0; *len = (size_t)bytes; fclose(f); return data;
}
int main(int argc, char **argv) {
    if (argc < 3 || argc > 5) { fprintf(stderr, "usage: probe MODEL_DIR WAV [CYCLES=3] [mmap|mem]\n"); return 2; }
    int cycles = argc > 3 ? atoi(argv[3]) : 3;
    int mem = argc > 4 && !strcmp(argv[4], "mem");
    setenv("P2_THREADS", "4", 0); setenv("P2_CACHE_CODES", "0", 0);
    p2_verbose = 0;
    float *audio; int n, rate, channels;
    if (p2_wav_read(argv[2], &audio, &n, &rate, &channels)) return 3;
    printf("{\"pid\":%d,\"model_io\":\"%s\",\"packed_decoder\":%s,\"subsample_block\":%d,\"attention_query_block\":%d,\"audio_seconds\":%.6f}\n",
           getpid(), mem ? "read buffer" : "mmap", getenv("P2_PACKED_DECODER") && strcmp(getenv("P2_PACKED_DECODER"), "0") ? "true" : "false",
           getenv("P2_SUBSAMPLE_BLOCK") ? atoi(getenv("P2_SUBSAMPLE_BLOCK")) : 0,
           getenv("P2_ATTENTION_QUERY_BLOCK") ? atoi(getenv("P2_ATTENTION_QUERY_BLOCK")) : 0, (double)n / rate);
    phase("baseline", 0, 0);
    pthread_t monitor; atomic_store(&sampling, 1); pthread_create(&monitor, NULL, sample, NULL);
    for (int cycle = 1; cycle <= cycles; cycle++) {
        size_t bin_len = 0, json_len = 0, tokens_len = 0; char *bin = NULL;
        double start = now(); P2Engine *engine;
        if (mem) {
            bin = read_file(argv[1], "weights.bin", &bin_len);
            char *json = read_file(argv[1], "weights.json", &json_len);
            char *tokens = read_file(argv[1], "tokens.txt", &tokens_len);
            engine = bin && json && tokens ? p2_engine_open_mem(bin, bin_len, json, json_len, tokens, tokens_len) : NULL;
            free(json); free(tokens);
        } else engine = p2_engine_open(argv[1]);
        if (!engine) { free(bin); return 4; }
        phase("loaded", cycle, now() - start);
        for (int pass = 0; pass < 2; pass++) {
            P2Result result; start = now();
            if (p2_transcribe(engine, audio, n, rate, &result)) return 5;
            phase(pass ? "warm_decode" : "first_decode", cycle, now() - start);
            char *json = p2_result_json(&result);
            printf("{\"cycle\":%d,\"pass\":%d,\"result\":%s,\"tokens\":[", cycle, pass, json);
            for (int i = 0; i < result.n_tokens; i++) printf("%s[%d,%d,%d]", i ? "," : "", result.tokens[i].id, result.tokens[i].frame, result.tokens[i].duration);
            puts("]}"); fflush(stdout); free(json); p2_result_free(&result);
        }
        start = now(); p2_engine_close(engine); free(bin);
        phase("closed", cycle, now() - start);
#ifdef __GLIBC__
        if (getenv("PHONON_PROBE_TRIM")) { malloc_trim(0); phase("closed_trim", cycle, now() - start); }
#endif
    }
    atomic_store(&sampling, 0); pthread_join(monitor, NULL);
    printf("{\"sampled_peak_rss_kib\":%ld,\"sampled_peak_pss_kib\":%ld,\"sampled_peak_rss_plus_swap_kib\":%ld}\n", peak_rss, peak_pss, peak_rss_swap);
    free(audio); return 0;
}
