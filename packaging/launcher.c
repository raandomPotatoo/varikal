/* Varikal.exe: runs the Python that is in the same folder.
 *
 *   Varikal.exe [file]       opens the app
 *   Varikal.exe -m module    behaves like pythonw.exe; the app starts its own
 *                            background jobs this way
 */
#include <windows.h>
#include <stdlib.h>

typedef int (*PyMain)(int, wchar_t **);

int WINAPI wWinMain(HINSTANCE self, HINSTANCE prev, LPWSTR line, int show)
{
    wchar_t folder[MAX_PATH * 4];
    int argc, n = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    wchar_t **out = calloc(argc + 4, sizeof *out);

    GetModuleFileNameW(NULL, folder, MAX_PATH * 4);
    out[n++] = _wcsdup(folder);
    *wcsrchr(folder, L'\\') = 0;

    /* Another Python on this computer must not lend its packages to this one. */
    SetEnvironmentVariableW(L"PYTHONHOME", NULL);
    SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");

    if (argc < 2 || argv[1][0] != L'-') {
        out[n++] = L"-m";
        out[n++] = L"varikal";
    }
    for (int i = 1; i < argc; i++)
        out[n++] = argv[i];

    SetDllDirectoryW(folder);
    HMODULE python = LoadLibraryW(L"python312.dll");
    PyMain run = python ? (PyMain)(void *)GetProcAddress(python, "Py_Main") : NULL;
    if (!run) {
        MessageBoxW(NULL, L"Part of Varikal is missing. Please install it again.", L"Varikal", MB_ICONERROR);
        return 1;
    }
    SetDllDirectoryW(NULL);
    return run(n, out);
}
