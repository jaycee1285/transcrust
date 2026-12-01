/* Test-only inclusion exposes the pinned engine's static pre_encode function.
 * Link against its static archive: the archive's encoder.o is not pulled in,
 * because this translation unit supplies the public encoder entry points. */
#define _GNU_SOURCE
#include "encoder.c"
#include <stdint.h>

static uint32_t random_state = 2463534242u;
static float value(void) {
    random_state ^= random_state << 13;
    random_state ^= random_state >> 17;
    random_state ^= random_state << 5;
    return ((int)(random_state % 8193) - 4096) * (1.0f / 2048.0f);
}
static void compare(const float *reference, const float *candidate, size_t count,
                     int frames, int block, const char *stage) {
    for (size_t i = 0; i < count; i++) {
        if (memcmp(reference + i, candidate + i, sizeof(float))) {
            fprintf(stderr, "%s mismatch frames=%d block=%d at %zu: %.9g != %.9g\n",
                    stage, frames, block, i, reference[i], candidate[i]);
            exit(3);
        }
    }
}
int main(int argc, char **argv) {
    if (argc != 2) return 1;
    setenv("P2_THREADS", "4", 1);
    setenv("P2_PACKED_DECODER", "1", 1);
    setenv("P2_CACHE_CODES", "0", 1);
    p2_verbose = 0;
    P2Engine *engine = p2_engine_open(argv[1]);
    if (!engine) return 2;
    const P2Model *model = p2_engine_model(engine);
    const int lengths[] = {1,2,3,7,8,9,15,16,17,63,64,65,119,120,121,127,128,129,
                           135,136,137,143,144,145,247,248,249,255,256,257,
                           263,264,265,3000,3001,3007,3008,3009,3200,3201,3501};
    const int blocks[] = {1,4,8,16,31};
    size_t checked = 0;
    for (size_t which = 0; which < sizeof lengths / sizeof lengths[0]; which++) {
        int frames = lengths[which];
        float *mel = malloc((size_t)frames * P2_N_MELS * sizeof(float));
        for (size_t i = 0; i < (size_t)frames * P2_N_MELS; i++) mel[i] = value();
        float *reference;
        int rows = pre_encode_full(&model->enc.subsampling, mel, frames, &reference);
        for (size_t b = 0; b < sizeof blocks / sizeof blocks[0]; b++) {
            char setting[16]; snprintf(setting, sizeof setting, "%d", blocks[b]);
            setenv("P2_SUBSAMPLE_BLOCK", setting, 1);
            float *candidate;
            int actual = pre_encode(&model->enc.subsampling, mel, frames, &candidate);
            if (rows != actual) return 4;
            compare(reference, candidate, (size_t)rows * P2_D_MODEL, frames, blocks[b], "subsample");
            free(candidate); checked++;
        }
        /* Check the unchanged full-attention encoder across both allocation
         * paths at short, nonaligned and long sequence boundaries. */
        if (frames == 129 || frames == 265 || frames == 3001) {
            float *full, *blocked; int full_rows, blocked_rows;
            setenv("P2_SUBSAMPLE_BLOCK", "0", 1);
            if (p2_encoder(model, mel, frames, &full, &full_rows)) return 5;
            setenv("P2_SUBSAMPLE_BLOCK", "16", 1);
            if (p2_encoder(model, mel, frames, &blocked, &blocked_rows)) return 5;
            if (full_rows != blocked_rows) return 6;
            compare(full, blocked, (size_t)full_rows * P2_JOINT_DIM, frames, 16, "full encoder");
            free(full); free(blocked);
        }
        printf("frames=%d rows=%d all block sizes exact\n", frames, rows); fflush(stdout);
        free(reference); free(mel);
    }
    p2_engine_close(engine);
    printf("%zu subsampler comparisons and 3 complete encoder comparisons bit-identical\n", checked);
    return 0;
}
