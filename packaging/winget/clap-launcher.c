// clap.exe portable launcher: forwards all arguments to python\python.exe -m clap_compiler
// Cross-compiled for x86_64-windows with the pinned Zig toolchain.
#include <windows.h>
#include <stdio.h>

static wchar_t *quote_arg(const wchar_t *arg, wchar_t *out) {
    // simple quoting: wrap in quotes if whitespace or quotes present, doubling inner quotes preceded by backslash rule simplified
    int need = 0;
    for (const wchar_t *p = arg; *p; p++) {
        if (*p == L' ' || *p == L'\t' || *p == L'"') { need = 1; break; }
    }
    wchar_t *o = out;
    if (!need) {
        wcscpy(out, arg);
        return out + wcslen(arg);
    }
    *o++ = L'"';
    for (const wchar_t *p = arg; *p; p++) {
        if (*p == L'"') { *o++ = L'\\'; *o++ = L'"'; }
        else *o++ = *p;
    }
    *o++ = L'"';
    *o = 0;
    return o;
}

int wmain(int argc, wchar_t **argv) {
    wchar_t self[MAX_PATH];
    DWORD n = GetModuleFileNameW(NULL, self, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) return 101;
    wchar_t *sep = wcsrchr(self, L'\\');
    if (!sep) return 102;
    *sep = 0;

    wchar_t python[MAX_PATH];
    _snwprintf(python, MAX_PATH, L"%s\\python\\python.exe", self);

    // command line: "python" -m clap_compiler args...
    // buffer sized generously
    size_t cap = 32768;
    wchar_t *cmd = (wchar_t *)calloc(cap, sizeof(wchar_t));
    if (!cmd) return 103;
    wchar_t *o = cmd;
    o += _snwprintf(o, cap, L"\"%s\" -m clap_compiler", python);
    for (int i = 1; i < argc; i++) {
        wchar_t buf[4096];
        wchar_t *end = quote_arg(argv[i], buf);
        *o++ = L' ';
        size_t len = end - buf;
        if ((size_t)(o - cmd) + len + 1 >= cap) break;
        wcsncpy(o, buf, len);
        o += len;
    }
    *o = 0;

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    ZeroMemory(&pi, sizeof(pi));

    wchar_t cwd[MAX_PATH];
    GetCurrentDirectoryW(MAX_PATH, cwd);

    BOOL ok = CreateProcessW(
        python, cmd, NULL, NULL, TRUE, 0, NULL, cwd, &si, &pi);
    if (!ok) {
        fwprintf(stderr, L"clap: failed to start embedded Python at %s (error %lu)\n", python, GetLastError());
        free(cmd);
        return 104;
    }
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD code = 1;
    GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    free(cmd);
    return (int)code;
}
