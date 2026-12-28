/* workroom.exe: the app in this terminal, in the folder it is typed in, with the Python of this copy.
   Built by packaging/build_bundle.py when a C compiler (MSVC's cl) is there:
       cl /nologo /O2 terminal.c launcher.res /Fe:workroom.exe
   It sits in bin\, beside runtime\python\python.exe and app\main.py. A .cmd would do the same and spoil
   the message: cmd reads %, ^ and quotes in it once more, and asks "Terminate batch job?" after Ctrl+C. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

/* Ctrl+C and Ctrl+Break are Python's to answer; this program waits for it to end. */
static BOOL WINAPI stay(DWORD what) {
    return what == CTRL_C_EVENT || what == CTRL_BREAK_EVENT;
}

/* The words after the program's own name, as they were typed: nothing of them is quoted anew. */
static const wchar_t *words(const wchar_t *line) {
    if (*line == L'"') {
        line++;
        while (*line && *line != L'"') line++;
        if (*line) line++;
    } else {
        while (*line && *line != L' ' && *line != L'\t') line++;
    }
    while (*line == L' ' || *line == L'\t') line++;
    return line;
}

/* A handle the Python may have too, whether this program got it from a terminal, a pipe or a file. */
static HANDLE shared(DWORD which) {
    HANDLE own = GetStdHandle(which), copy = NULL, me = GetCurrentProcess();
    if (own == NULL || own == INVALID_HANDLE_VALUE) return own;
    return DuplicateHandle(me, own, me, &copy, 0, TRUE, DUPLICATE_SAME_ACCESS) ? copy : own;
}

int wmain(void) {
    static wchar_t folder[32768];
    DWORD length = GetModuleFileNameW(NULL, folder, 32768);
    if (length == 0 || length >= 32768) return 1;
    for (int up = 0; up < 2; up++) {  /* bin\workroom.exe */
        wchar_t *slash = wcsrchr(folder, L'\\');
        if (slash) *slash = L'\0';
    }
    const wchar_t *typed = words(GetCommandLineW());
    size_t size = 2 * wcslen(folder) + wcslen(typed) + 128;
    wchar_t *line = malloc(size * sizeof(wchar_t));
    if (!line) return 1;
    /* -E: PYTHONHOME and PYTHONPATH of the terminal are for the user's programs, which the agent's commands are; -s: and so are the
       packages of the user's own Python. */
    swprintf(line, size, L"\"%ls\\runtime\\python\\python.exe\" -E -s \"%ls\\app\\main.py\" --terminal %ls", folder, folder, typed);

    STARTUPINFOW startup = { sizeof(startup) };
    startup.dwFlags = STARTF_USESTDHANDLES;
    startup.hStdInput = shared(STD_INPUT_HANDLE);
    startup.hStdOutput = shared(STD_OUTPUT_HANDLE);
    startup.hStdError = shared(STD_ERROR_HANDLE);
    /* The Python ends when this program is ended from outside; what it has started on its own (the app without a window) goes on. */
    HANDLE job = CreateJobObjectW(NULL, NULL);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = { 0 };
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK;
    if (job) SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits));
    SetConsoleCtrlHandler(stay, TRUE);

    PROCESS_INFORMATION process;
    if (!CreateProcessW(NULL, line, NULL, NULL, TRUE, CREATE_SUSPENDED, NULL, NULL, &startup, &process)) {
        fwprintf(stderr, L"Workroom Agent could not start %ls\\runtime\\python\\python.exe\n", folder);
        return 1;
    }
    if (job) AssignProcessToJobObject(job, process.hProcess);
    ResumeThread(process.hThread);
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD code = 1;
    GetExitCodeProcess(process.hProcess, &code);
    return (int)code;
}
