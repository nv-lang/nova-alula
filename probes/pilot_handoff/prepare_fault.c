#define _GNU_SOURCE
#include <dlfcn.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>

/* Stop only at publication of the staged instance, never at file writes. */
int rename(const char *source, const char *target) {
    int (*publish)(const char *, const char *) = dlsym(RTLD_NEXT, "rename");
    const char *phase = getenv("ALULA_TEST_PUBLISH_STOP");
    int watched = phase && strncmp(source, ".alula/.prepare-", 16) == 0
        && strchr(source + 16, '/') == NULL;
    if (watched && strcmp(phase, "before") == 0) {
        raise(SIGSTOP);
    }
    int result = publish(source, target);
    if (watched && result == 0 && strcmp(phase, "after") == 0) {
        raise(SIGSTOP);
    }
    return result;
}
