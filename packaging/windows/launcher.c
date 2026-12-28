/* Workroom Agent.exe: starts the app with the Python beside it, with no console window.
   Built by packaging/build_bundle.py when a C compiler (MSVC's cl) is there:
       cl /nologo /O2 launcher.c launcher.res /link /SUBSYSTEM:WINDOWS shell32.lib user32.lib
   The folder it sits in holds runtime\python\pythonw.exe and app\main.py. -E and -s: whatever Python and packages the user
   has besides, and says so in PYTHONHOME, are not this one's. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR arguments, int show) {
    wchar_t folder[MAX_PATH], line[8192];
    DWORD length = GetModuleFileNameW(NULL, folder, MAX_PATH);
    if (length == 0 || length >= MAX_PATH) return 1;
    wchar_t *slash = wcsrchr(folder, L'\\');
    if (slash) *slash = L'\0';
    swprintf(line, 8192, L"\"%ls\\runtime\\python\\pythonw.exe\" -E -s \"%ls\\app\\main.py\" %ls", folder, folder, arguments);
    STARTUPINFOW startup = { sizeof(startup) };
    PROCESS_INFORMATION process;
    if (!CreateProcessW(NULL, line, NULL, NULL, FALSE, 0, NULL, folder, &startup, &process)) {
        MessageBoxW(NULL, L"Workroom Agent could not start its Python runtime (runtime\\python\\pythonw.exe).",
                    L"Workroom Agent", MB_ICONERROR);
        return 1;
    }
    CloseHandle(process.hThread);
    CloseHandle(process.hProcess);
    return 0;
}
