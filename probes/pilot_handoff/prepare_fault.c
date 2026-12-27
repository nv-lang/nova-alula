#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <limits.h>
#include <signal.h>
#include <stdbool.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static atomic_bool pinned_snapshot_renamed;

int rename(const char *source, const char *target) {
    int (*publish)(const char *, const char *) = dlsym(RTLD_NEXT, "rename");
    const char *phase = getenv("ALULA_TEST_PUBLISH_STOP");
    const char *fault = getenv("ALULA_TEST_PREPARE_FAULT");
    bool staging = strncmp(source, ".alula/.prepare-", 16) == 0;
    bool watched = phase && staging && strchr(source + 16, '/') == NULL;
    const char *target_name = strrchr(target, '/');
    bool pin = staging && target_name && strcmp(target_name + 1, "inst.snapshot") == 0
        && access(target, F_OK) == 0;
    if (pin && fault && strcmp(fault, "snapshot-rename") == 0) {
        errno = EIO;
        return -1;
    }
    if (pin && fault && strcmp(fault, "legacy-pins") == 0) {
        // Leave the readable first snapshot with empty pins at its old path.
        return unlink(source);
    }
    if (watched && strcmp(phase, "before") == 0) {
        raise(SIGSTOP);
    }
    int result = publish(source, target);
    if (pin && result == 0) {
        atomic_store(&pinned_snapshot_renamed, true);
    }
    if (watched && result == 0 && strcmp(phase, "after") == 0) {
        raise(SIGSTOP);
    }
    return result;
}

int fsync(int fd) {
    int (*sync)(int) = dlsym(RTLD_NEXT, "fsync");
    const char *fault = getenv("ALULA_TEST_PREPARE_FAULT");
    if (!fault) {
        return sync(fd);
    }
    char link[64];
    char path[PATH_MAX];
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    ssize_t length = readlink(link, path, sizeof path - 1);
    if (length < 0) {
        return sync(fd);
    }
    path[length] = '\0';
    char cwd[PATH_MAX];
    bool root_entry = strcmp(fault, "cwd-fsync") == 0
        && getcwd(cwd, sizeof cwd) && strcmp(path, cwd) == 0;
    const char *stage = strstr(path, "/.alula/.prepare-");
    bool snapshot_entry = strcmp(fault, "snapshot-fsync") == 0
        && atomic_load(&pinned_snapshot_renamed) && stage
        && strchr(stage + strlen("/.alula/"), '/') == NULL;
    if (root_entry || snapshot_entry) {
        errno = EIO;
        return -1;
    }
    return sync(fd);
}
