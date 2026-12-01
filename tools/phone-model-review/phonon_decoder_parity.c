/* Independent old expanded-table vs new packed-row decoder comparison.
 * No speech: deterministic synthetic encoder vectors, frozen token/state path. */
#define _GNU_SOURCE
#include "phonon2.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { CASES = 32, COUNT = P2_JOINT_DIM + P2_N_LOGITS + 4 * P2_LSTM_HIDDEN };
static void run(const char *directory, int packed, float *out) {
    setenv("P2_PACKED_DECODER", packed ? "1" : "0", 1);
    P2Engine *engine = p2_engine_open(directory);
    if (!engine) exit(2);
    const P2Model *model = p2_engine_model(engine);
    LSTMState state = {0};
    for (int test = 0; test < CASES; test++) {
        float dec[P2_JOINT_DIM], enc[P2_JOINT_DIM], logits[P2_N_LOGITS];
        int token = test == 0 ? P2_BLANK : (test * 2417) % P2_VOCAB;
        for (int i = 0; i < P2_JOINT_DIM; i++) enc[i] = ((i * 47 + test * 23) % 211 - 105) * 0.013f;
        p2_decoder_step(model, token, &state, dec);
        p2_joint(model, enc, dec, logits);
        memcpy(out, dec, sizeof dec); out += P2_JOINT_DIM;
        memcpy(out, logits, sizeof logits); out += P2_N_LOGITS;
        memcpy(out, &state, sizeof state); out += 4 * P2_LSTM_HIDDEN;
    }
    p2_engine_close(engine);
}
int main(int argc, char **argv) {
    if (argc != 2) return 1;
    setenv("P2_THREADS", "4", 1); setenv("P2_CACHE_CODES", "0", 1); p2_verbose = 0;
    size_t size = (size_t)CASES * COUNT * sizeof(float);
    float *reference = malloc(size), *packed = malloc(size);
    if (!reference || !packed) return 2;
    run(argv[1], 0, reference);
    run(argv[1], 1, packed);
    for (size_t i = 0; i < size / sizeof(float); i++) {
        if (memcmp(reference + i, packed + i, sizeof(float))) {
            fprintf(stderr, "decoder mismatch at float %zu: %.9g vs %.9g\n", i, reference[i], packed[i]); return 3;
        }
    }
    printf("%d decoder steps: %zu FP32 decoder outputs, LSTM states and joint logits bit-identical\n", CASES, size / sizeof(float));
    free(reference); free(packed); return 0;
}
