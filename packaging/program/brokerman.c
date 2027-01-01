/* "Deadlock Brokerman.exe": starts app\launcher.py with the Python beside it and hands on what it was given.
   --close closes everything that runs from this folder. The installer uses that before an update or a removal. */
#ifndef UNICODE
#define UNICODE
#endif
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <tlhelp32.h>
#include <wchar.h>

#define ROOM 32768
static const wchar_t NAME[] = L"Deadlock Brokerman";
static wchar_t here[ROOM], line[ROOM * 2], other[ROOM];

static int close_all(void) {
    HWND button = FindWindowW(NULL, NAME); /* his button on the taskbar: asked nicely first, so he can save */
    if (button) {
        PostMessageW(button, WM_CLOSE, 0, 0);
        for (int i = 0; i < 30 && IsWindow(button); i++) Sleep(100);
    }
    size_t long_ = wcslen(here);
    HANDLE all = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    PROCESSENTRY32W one = {.dwSize = sizeof one};
    for (BOOL more = Process32FirstW(all, &one); more; more = Process32NextW(all, &one)) {
        if (one.th32ProcessID == GetCurrentProcessId()) continue;
        HANDLE process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE | SYNCHRONIZE, FALSE, one.th32ProcessID);
        DWORD size = ROOM;
        if (!process) continue;
        if (QueryFullProcessImageNameW(process, 0, other, &size) && size > long_ + 1 && other[long_] == L'\\' && !_wcsnicmp(other, here, long_)) {
            TerminateProcess(process, 0);
            WaitForSingleObject(process, 5000);
        }
        CloseHandle(process);
    }
    CloseHandle(all);
    return 0;
}

int WINAPI wWinMain(HINSTANCE me, HINSTANCE before, LPWSTR asked, int show) {
    (void)me; (void)before; (void)show;
    GetModuleFileNameW(NULL, here, ROOM);
    wchar_t *end = wcsrchr(here, L'\\');
    if (end) *end = 0;
    if (!wcscmp(asked, L"--close")) return close_all();

    _snwprintf(line, ROOM, L"%ls\\python\\pythonw.exe", here);
    if (GetFileAttributesW(line) == INVALID_FILE_ATTRIBUTES) {
        MessageBoxW(NULL, L"The rest of him is not here.\n\nStill inside the zip? Right-click the zip, choose Extract All, "
                          L"and start him from the new folder.", NAME, MB_ICONINFORMATION | MB_SETFOREGROUND);
        return 1;
    }
    _snwprintf(line, ROOM * 2, L"\"%ls\\python\\pythonw.exe\" -E -s \"%ls\\app\\launcher.py\" %ls", here, here, asked);
    STARTUPINFOW how = {.cb = sizeof how};
    PROCESS_INFORMATION him;
    if (!CreateProcessW(NULL, line, NULL, NULL, FALSE, 0, NULL, here, &how, &him)) {
        _snwprintf(line, ROOM, L"Windows did not let him start (error %lu).\n\nA virus scanner may be holding him back.", GetLastError());
        MessageBoxW(NULL, line, NAME, MB_ICONWARNING | MB_SETFOREGROUND);
        return 1;
    }
    AllowSetForegroundWindow(him.dwProcessId); /* so his window opens in front */
    DWORD code = 0;
    if (WaitForSingleObject(him.hProcess, 4000) == WAIT_OBJECT_0) GetExitCodeProcess(him.hProcess, &code);
    return (int)code;
}
