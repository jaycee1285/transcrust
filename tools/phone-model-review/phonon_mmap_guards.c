/* Test-only inclusion exposes static span registration without an app API.
 * Link the paged build's static archive; its weights.o is not pulled twice. */
#define _GNU_SOURCE
#include "weights.c"
#include <assert.h>

static void boundaries(size_t page)
{
    P2PagingStats state = { .requested = 1, .effective = 1, .page_size = page };
    uintptr_t base = 0x10000000;
    Manifest mf = { .base = (const char *)base, .size = page * 8, .paging = &state };
    struct { size_t start, bytes, aligned, length; } cases[] = {
        {0, page, 0, page}, {1, 2*page, page, page},
        {63, page-126, 0, 0}, {page-64, page+128, page, page},
        {page, 3*page, page, 3*page}, {8*page, 1, 0, 0}
    };
    for (size_t i = 0; i < sizeof(cases)/sizeof(cases[0]); i++) {
        Weight w = {0};
        eviction_span(&mf, &w, 0, (void *)(base+cases[i].start), cases[i].bytes);
        assert(w.evict_len[0] == cases[i].length);
        if (w.evict_len[0]) {
            assert((uintptr_t)w.evict_addr[0] == base+cases[i].aligned);
            assert((uintptr_t)w.evict_addr[0] >= base+cases[i].start);
            assert((uintptr_t)w.evict_addr[0]+w.evict_len[0] <= base+cases[i].start+cases[i].bytes);
        }
    }
    Weight w = {0};
    eviction_span(&mf, &w, 0, (void *)(base-1), page);
    assert(w.evict_len[0] == 0);
    eviction_span(&mf, &w, 0, (void *)base, SIZE_MAX);
    assert(w.evict_len[0] == 0);
}

int main(void)
{
    boundaries(4096); boundaries(16384);
    setenv("P2_EVICT_WEIGHTS", "1", 1); setenv("P2_CACHE_CODES", "0", 1);
    unsigned char *heap = malloc(65536); assert(heap); memset(heap, 0xa5, 65536);
    P2Model model;
    assert(p2_load_weights_mem(&model, "{}", 2, heap, 65536) != 0);
    for (int i = 0; i < 65536; i++) assert(heap[i] == 0xa5);
    assert(!model.paging.effective && !model.paging.advice_calls); free(heap);

    FILE *file = tmpfile(); assert(file); assert(ftruncate(fileno(file), 65536) == 0);
    memset(&model, 0, sizeof model); model.map_len = 65536;
    model.map = mmap(NULL, model.map_len, PROT_READ, MAP_PRIVATE, fileno(file), 0);
    assert(model.map != MAP_FAILED); setenv("P2_CACHE_CODES", "1", 1);
    assert(load_from(&model, "{}", "guard test", model.map, model.map_len) != 0);
    assert(!model.paging.effective && !model.paging.advice_calls);
    munmap(model.map, model.map_len); fclose(file);
    puts("PASS: 4K/16K inward bounds; heap bytes unchanged on rejection; cache conflict rejected");
    return 0;
}
