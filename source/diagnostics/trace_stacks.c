// Sample only supervised engine threads, from their existing parent process.
#include <elfutils/libdwfl.h>
#include <stdio.h>
#include <unistd.h>

struct sample { Dwfl *dw; FILE *out; int depth; };
static int frame(Dwfl_Frame *f, void *arg) {
    struct sample *s = arg;
    Dwarf_Addr pc; bool activation;
    if (!dwfl_frame_pc(f, &pc, &activation)) return DWARF_CB_ABORT;
    if (!activation && pc) --pc;
    Dwfl_Module *module = dwfl_addrmodule(s->dw, pc);
    const char *name = module ? dwfl_module_addrname(module, pc) : NULL;
    fprintf(s->out, " %s\n", name ? name : "?");
    return ++s->depth >= 24 ? DWARF_CB_ABORT : DWARF_CB_OK;
}
static int thread(Dwfl_Thread *t, void *arg) {
    struct sample *s = arg;
    fprintf(s->out, "tid %d\n", dwfl_thread_tid(t));
    s->depth = 0;
    dwfl_thread_getframes(t, frame, s);
    return DWARF_CB_OK;
}
// Runtime symbols come from the packaged binaries. Avoid external debug-file lookup.
static int no_debug(Dwfl_Module *m, void **u, const char *n, Dwarf_Addr b,
                    const char *f, const char *l, GElf_Word crc, char **out) {
    (void)m; (void)u; (void)n; (void)b; (void)f; (void)l; (void)crc; (void)out;
    return -1;
}

int duo_sample(int pid, int fd) {
    Dwfl_Callbacks cb = {.find_elf=dwfl_linux_proc_find_elf, .find_debuginfo=no_debug};
    Dwfl *dw = dwfl_begin(&cb);
    if (!dw) return -1;
    int rc = dwfl_linux_proc_report(dw, pid);
    if (!rc) rc = dwfl_report_end(dw, NULL, NULL);
    if (!rc) rc = dwfl_linux_proc_attach(dw, pid, false);
    if (!rc) {
        FILE *out = fdopen(dup(fd), "w");
        if (out) {
            struct sample s = {dw, out, 0};
            rc = dwfl_getthreads(dw, thread, &s);
            fclose(out);
        } else rc = -1;
    }
    dwfl_end(dw);
    return rc;
}
