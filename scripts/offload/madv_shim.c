// LD_PRELOAD-Zusatz fuer die Large-4-Lesemessung: setzt nach jedem grossen Datei-mmap (>= 1 GiB) ein madvise.
// MADV_SHIM=seq -> MADV_SEQUENTIAL (Kernel liest bei Seitenfehlern grosse Bloecke voraus, statt einzelner 4-KB-Seiten).
// Bauen: gcc -O2 -shared -fPIC -o madv_shim.so madv_shim.c -ldl
// Nutzen: MADV_SHIM=seq LD_PRELOAD=/pfad/madv_shim.so llama-server ...
#define _GNU_SOURCE
#include <dlfcn.h>
#include <sys/mman.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static void *(*real_mmap)(void *, size_t, int, int, int, off_t);
void *mmap(void *a, size_t l, int p, int f, int fd, off_t o) {
  if (!real_mmap) real_mmap = (void *(*)(void *, size_t, int, int, int, off_t))dlsym(RTLD_NEXT, "mmap");
  void *r = real_mmap(a, l, p, f, fd, o);
  const char *m = getenv("MADV_SHIM");
  if (r != MAP_FAILED && fd >= 0 && l >= (1UL << 30) && m) {
    int adv = !strcmp(m, "seq") ? MADV_SEQUENTIAL : !strcmp(m, "willneed") ? MADV_WILLNEED : MADV_NORMAL;
    int rc = madvise(r, l, adv);
    fprintf(stderr, "madv_shim: mmap fd=%d len=%zu -> madvise(%s)=%d\n", fd, l, m, rc);
  }
  return r;
}
void *mmap64(void *a, size_t l, int p, int f, int fd, off_t o) { return mmap(a, l, p, f, fd, o); }
