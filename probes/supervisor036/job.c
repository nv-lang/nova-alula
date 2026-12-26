// Windows 10+ smoke test. All processes are this test binary in a private run.
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

static wchar_t exe[32768], key[128];
static HANDLE ready, verified;
static DWORD *ids;
#define CHECK(expr) do { if (!(expr)) { fwprintf(stderr,L"failure at %d, Win32 %lu\n",__LINE__,GetLastError()); ExitProcess(1); } } while (0)

static HANDLE launch(const wchar_t *mode, HANDLE job) {
    wchar_t cmd[256];
    STARTUPINFOEXW si = {0};
    PROCESS_INFORMATION pi = {0};
    DWORD flags = CREATE_NO_WINDOW;
    CHECK(swprintf(cmd,256,L"probe %ls %ls",mode,key)>0);
    si.StartupInfo.cb = sizeof(STARTUPINFOW);
    if (job) {
        SIZE_T bytes = 0;
        InitializeProcThreadAttributeList(NULL,1,0,&bytes);
        CHECK(bytes>0);
        si.lpAttributeList = HeapAlloc(GetProcessHeap(),0,bytes);
        CHECK(si.lpAttributeList);
        CHECK(InitializeProcThreadAttributeList(si.lpAttributeList,1,0,&bytes));
        CHECK(UpdateProcThreadAttribute(si.lpAttributeList,0,PROC_THREAD_ATTRIBUTE_JOB_LIST,
                                         &job,sizeof(job),NULL,NULL));
        si.StartupInfo.cb = sizeof(si);
        flags |= EXTENDED_STARTUPINFO_PRESENT;
    }
    // No inherited handles. The only job handle stays in the observer.
    CHECK(CreateProcessW(exe,cmd,NULL,NULL,FALSE,flags,NULL,NULL,&si.StartupInfo,&pi));
    if (job) {
        DeleteProcThreadAttributeList(si.lpAttributeList);
        HeapFree(GetProcessHeap(),0,si.lpAttributeList);
    }
    CloseHandle(pi.hThread);
    return pi.hProcess;
}

int wmain(int argc, wchar_t **argv) {
    DWORD n = GetModuleFileNameW(NULL,exe,32768);
    CHECK(n>0 && n<32768);
    if (argc==1) {
        CHECK(swprintf(key,128,L"Local\\AlulaJob-%lu-%llu",GetCurrentProcessId(),GetTickCount64())>0);
    } else {
        CHECK(argc==3 && wcslen(argv[2])<128);
        wcscpy_s(key,128,argv[2]);
    }
    wchar_t event[144];
    CHECK(swprintf(event,144,L"%ls-ready",key)>0);
    HANDLE map=CreateFileMappingW(INVALID_HANDLE_VALUE,NULL,PAGE_READWRITE,0,8,key);
    CHECK(map && (argc!=1 || GetLastError()!=ERROR_ALREADY_EXISTS));
    ids=MapViewOfFile(map,FILE_MAP_ALL_ACCESS,0,0,8);
    CHECK(ids);
    ready=CreateEventW(NULL,TRUE,FALSE,event);
    CHECK(ready && (argc!=1 || GetLastError()!=ERROR_ALREADY_EXISTS));
    CHECK(swprintf(event,144,L"%ls-verified",key)>0);
    verified=CreateEventW(NULL,TRUE,FALSE,event);
    CHECK(verified && (argc!=1 || GetLastError()!=ERROR_ALREADY_EXISTS));
    if (argc==1) {
        HANDLE watcher=launch(L"watcher",NULL);
        CHECK(WaitForSingleObject(verified,8000)==WAIT_OBJECT_0);
        HANDLE parent=OpenProcess(SYNCHRONIZE,FALSE,ids[0]);
        HANDLE child=OpenProcess(SYNCHRONIZE,FALSE,ids[1]);
        CHECK(parent && child);
        CHECK(WaitForSingleObject(parent,0)==WAIT_TIMEOUT);
        CHECK(WaitForSingleObject(child,0)==WAIT_TIMEOUT);
        CHECK(TerminateProcess(watcher,7));
        CHECK(WaitForSingleObject(watcher,3000)==WAIT_OBJECT_0);
        CHECK(WaitForSingleObject(parent,3000)==WAIT_OBJECT_0);
        CHECK(WaitForSingleObject(child,3000)==WAIT_OBJECT_0);
        CloseHandle(parent); CloseHandle(child); CloseHandle(watcher);
        puts("PASS atomic membership, observer crash, parent and immediate descendant ended");
        return 0;
    }
    if (!wcscmp(argv[1],L"watcher")) {
        HANDLE job=CreateJobObjectW(NULL,NULL);
        CHECK(job);
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION li={0};
        li.BasicLimitInformation.LimitFlags=JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        CHECK(SetInformationJobObject(job,JobObjectExtendedLimitInformation,&li,sizeof(li)));
        HANDLE root=launch(L"parent",job);
        CHECK(WaitForSingleObject(ready,7000)==WAIT_OBJECT_0);
        BOOL member=FALSE;
        CHECK(IsProcessInJob(root,job,&member) && member);
        HANDLE child=OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,FALSE,ids[1]);
        CHECK(child && IsProcessInJob(child,job,&member) && member);
        CloseHandle(child);
        CHECK(SetEvent(verified));
    } else if (!wcscmp(argv[1],L"parent")) {
        ids[0]=GetCurrentProcessId();
        CloseHandle(launch(L"child",NULL));
    } else {
        CHECK(!wcscmp(argv[1],L"child"));
        ids[1]=GetCurrentProcessId();
        CHECK(SetEvent(ready));
    }
    Sleep(15000);
    return 2;
}
