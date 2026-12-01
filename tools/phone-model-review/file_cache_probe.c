/* Post-replay diagnostic only: observe file-cache pages without faulting data.
 * This is not an ASR process or physical-peak budget measurement. */
#define _GNU_SOURCE
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdio.h>
#include <stdint.h>
#include <errno.h>

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    int fd = open(argv[1], O_RDONLY); if (fd < 0) return 2;
    struct stat st; long page = sysconf(_SC_PAGESIZE);
    if (fstat(fd, &st) || st.st_size <= 0 || page <= 0) { close(fd); return 2; }
    size_t bytes = (size_t)st.st_size, pages = (bytes + page - 1) / page;
    void *map = mmap(NULL, bytes, PROT_NONE, MAP_PRIVATE, fd, 0); close(fd);
    if (map == MAP_FAILED) return 2;
    unsigned char vector[4096]; size_t cached = 0; int error = 0;
    for (size_t first = 0; first < pages;) {
        size_t count = pages - first < sizeof vector ? pages - first : sizeof vector;
        size_t length = bytes - first * page < count * page ? bytes - first * page : count * page;
        if (mincore((char *)map + first * page, length, vector)) { error = errno; break; }
        for (size_t i = 0; i < count; i++) cached += vector[i] & 1;
        first += count;
    }
    /* Conservatively reject non-owned files: kernels may mask residency to all
     * ones for callers without ownership/write permission. Do not call that a
     * measured cache residency, even if mincore returned success. */
    int known = !error && st.st_uid == geteuid();
    printf("{\"file_bytes\":%zu,\"page_size\":%ld,\"pages\":%zu,\"reported_cached_pages\":%zu,\"reported_cached_bytes\":%zu,\"all_pages_resident\":%s,\"cache_known\":%s,\"owned_by_effective_uid\":%s,\"errno\":%d,\"physical_peak_budget_pass\":null,\"scope\":\"post-replay cache snapshot through PROT_NONE mapping; no data read or ASR peak claim\"}\n",
        bytes, page, pages, cached, cached * page, cached == pages ? "true" : "false",
        known ? "true" : "false", st.st_uid == geteuid() ? "true" : "false", error);
    munmap(map, bytes); return known ? 0 : 3;
}
