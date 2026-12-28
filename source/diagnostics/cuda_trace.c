// Optional CUDA driver injection for DUO. No CUDA work is submitted by the tracer.
#define _GNU_SOURCE
#include <cupti.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

enum { CAPACITY = 1024, MAX_SLOTS = 64 };
enum family { DRIVER, KERNEL, HEALTH };
static const char *const families[] = {"driver", "kernel", "health"};
struct record {
    uint64_t seq, start, end;
    int32_t gpu, result;
    uint32_t tid, correlation;
    char event[32], operation[96];
};
_Static_assert(sizeof(struct record) == 168, "Python CUDA_RECORD mismatch");

struct ring { struct record *data; uint64_t count; };
static struct ring rings[MAX_SLOTS + 1][3];
static pthread_mutex_t mutex = PTHREAD_MUTEX_INITIALIZER;
static CUpti_SubscriberHandle subscriber;

static uint64_t CUPTIAPI timestamp(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

static void emit(int gpu, enum family family, const char *event, const char *operation,
                 uint64_t start, uint64_t end, uint32_t correlation, int result) {
    if (gpu < 0 || gpu >= MAX_SLOTS) gpu = -1;
    pthread_mutex_lock(&mutex);
    struct ring *r = &rings[gpu+1][family];
    if (!r->data) {
        char path[4096];
        snprintf(path, sizeof path, "%s/cuda-%s-%d-%d-%s.ring", getenv("DUO_TRACE_DIR"),
                 getenv("DUO_TRACE_ENGINE"), getpid(), gpu, families[family]);
        r->data = MAP_FAILED;
        int fd = open(path, O_RDWR | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
        if (fd >= 0) {
            size_t bytes = sizeof(struct record) * CAPACITY;
            if (ftruncate(fd, bytes) == 0)
                r->data = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
            close(fd);
        }
    }
    if (r->data != MAP_FAILED) {
        struct record *e = &r->data[r->count % CAPACITY];
        __atomic_store_n(&e->seq, 0, __ATOMIC_SEQ_CST);
        e->gpu = gpu; e->result = result; e->tid = syscall(SYS_gettid);
        e->correlation = correlation; e->start = start; e->end = end;
        snprintf(e->event, sizeof e->event, "%s", event);
        snprintf(e->operation, sizeof e->operation, "%s", operation);
        __atomic_store_n(&e->seq, ++r->count, __ATOMIC_RELEASE);
    }
    pthread_mutex_unlock(&mutex);
}

static void CUPTIAPI driver(void *user, CUpti_CallbackDomain domain, CUpti_CallbackId id,
                             const void *raw) {
    (void)user; (void)id;
    if (domain != CUPTI_CB_DOMAIN_DRIVER_API) return;
    const CUpti_CallbackData *cb = raw;
    const char *op = cb->functionName;
    int exiting = cb->callbackSite == CUPTI_API_EXIT;
    int result = exiting && cb->functionReturnValue ? *(CUresult *)cb->functionReturnValue : 0;
    int launch = strstr(op, "Launch") != NULL;
    int sync = strstr(op, "Synchronize") != NULL;
    int error = result && result != CUDA_ERROR_NOT_READY;
    int tracked = launch || sync || strstr(op, "Load") || strstr(op, "Alloc")
          || strstr(op, "Memcpy") || strstr(op, "Memset");
    if (!tracked && !error) return;
    static _Thread_local CUcontext last;
    static _Thread_local uint32_t slot;
    if (cb->context && cb->context != last) {
        if (cuptiGetDeviceId(cb->context, &slot) == CUPTI_SUCCESS) last = cb->context;
        else last = NULL;
    }
    int gpu = cb->context && last == cb->context ? (int)slot : -1;
    uint64_t now = timestamp();
    if (!exiting && cb->correlationData) *cb->correlationData = now;
    uint64_t start = exiting && tracked && cb->correlationData && *cb->correlationData ? *cb->correlationData : now;
    const char *event = !exiting ? "api-enter" : launch && !error ? "submitted" : "api-exit";
    emit(gpu, DRIVER, event, op, start, exiting ? now : 0, cb->correlationId, result);
    if (error) {
        int timeout = result == CUDA_ERROR_TIMEOUT || result == CUDA_ERROR_LAUNCH_TIMEOUT;
        emit(gpu, HEALTH, timeout ? "cuda-timeout" : "cuda-error", op, start, now,
             cb->correlationId, result);
    }
}

static void CUPTIAPI request(uint8_t **buffer, size_t *size, size_t *max) {
    *size = 128 * 1024; *max = 0; *buffer = malloc(*size);
    if (!*buffer) *size = 0;
}
static void CUPTIAPI complete(CUcontext ctx, uint32_t stream, uint8_t *buffer,
                              size_t size, size_t valid) {
    (void)size;
    CUpti_Activity *record = NULL;
    while (cuptiActivityGetNextRecord(buffer, valid, &record) == CUPTI_SUCCESS) {
        if (record->kind == CUPTI_ACTIVITY_KIND_CONCURRENT_KERNEL) {
            CUpti_ActivityKernel13 *k = (CUpti_ActivityKernel13 *)record;
            emit(k->deviceId, KERNEL, k->end ? "kernel-complete" : "kernel-incomplete",
                 k->name ? k->name : "unnamed", k->start, k->end, k->correlationId, 0);
        }
    }
    size_t lost = 0;
    if (cuptiActivityGetNumDroppedRecords(ctx, stream, &lost) == CUPTI_SUCCESS && lost)
        emit(-1, HEALTH, "dropped-records", "CUPTI activity buffer", timestamp(), 0, 0, lost);
    free(buffer);
}

#define CHECK(call) do { CUptiResult rc = (call); if (rc != CUPTI_SUCCESS) { \
    emit(-1, HEALTH, "cupti-error", #call, timestamp(), 0, 0, rc); return 0; } } while (0)

// The periodic CUPTI worker delivers full buffers only. Request completed partial
// buffers too, without synchronizing an engine stream or forcing unfinished records.
static void *flush_completed(void *unused) {
    (void)unused;
    while (1) {
        sleep(1);
        if (cuptiActivityFlushAll(0) != CUPTI_SUCCESS) break;
    }
    return NULL;
}

int InitializeInjection(void) {
    if (!getenv("DUO_TRACE_DIR") || !getenv("DUO_TRACE_ENGINE")) return 0;
    CHECK(cuptiSubscribe(&subscriber, driver, NULL));
    CHECK(cuptiActivityRegisterTimestampCallback(timestamp));
    CHECK(cuptiActivityRegisterCallbacks(request, complete));
    CHECK(cuptiActivityEnable(CUPTI_ACTIVITY_KIND_CONCURRENT_KERNEL));
    CHECK(cuptiActivityFlushPeriod(200));
    CHECK(cuptiEnableDomain(1, subscriber, CUPTI_CB_DOMAIN_DRIVER_API));
    pthread_t thread;
    if (!pthread_create(&thread, NULL, flush_completed, NULL)) pthread_detach(thread);
    emit(-1, HEALTH, "ready", "CUPTI", timestamp(), 0, 0, 0);
    return 1;
}
