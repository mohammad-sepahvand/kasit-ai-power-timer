"""Windows desktop power timer."""
from datetime import datetime, timedelta
import json
import queue
import winsound
import ctypes
import uuid
import base64
import math
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox


def sleep_windows():
    # PowerShell enables the shutdown privilege through a native API wrapper.
    code = r'''
using System;
using System.Runtime.InteropServices;
public class Power {
 [StructLayout(LayoutKind.Sequential, Pack=4)] struct TokenPrivilege { public uint Count; public long Luid; public uint Attributes; }
 [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
 [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
 [DllImport("advapi32.dll", SetLastError=true)] static extern bool OpenProcessToken(IntPtr p, uint access, out IntPtr token);
 [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)] static extern bool LookupPrivilegeValue(string system, string name, out long luid);
 [DllImport("advapi32.dll", SetLastError=true)] static extern bool AdjustTokenPrivileges(IntPtr token, bool disable, ref TokenPrivilege state, uint length, IntPtr previous, IntPtr returned);
 [DllImport("powrprof.dll", SetLastError=true)] [return: MarshalAs(UnmanagedType.U1)] static extern bool SetSuspendState([MarshalAs(UnmanagedType.U1)] bool hibernate, [MarshalAs(UnmanagedType.U1)] bool force, [MarshalAs(UnmanagedType.U1)] bool disableWake);
 public static void Sleep() {
  IntPtr token;
  if (!OpenProcessToken(GetCurrentProcess(), 0x28, out token)) throw new System.ComponentModel.Win32Exception();
  try {
   TokenPrivilege state = new TokenPrivilege(); state.Count=1; state.Attributes=2;
   if (!LookupPrivilegeValue(null, "SeShutdownPrivilege", out state.Luid)) throw new System.ComponentModel.Win32Exception();
   if (!AdjustTokenPrivileges(token, false, ref state, 0, IntPtr.Zero, IntPtr.Zero) || Marshal.GetLastWin32Error()!=0) throw new System.ComponentModel.Win32Exception();
   if (!SetSuspendState(false, false, false)) throw new System.ComponentModel.Win32Exception();
  } finally { CloseHandle(token); }
 }
}
'''
    script = "Add-Type -TypeDefinition @'\n" + code + "\n'@\n[Power]::Sleep()"
    shell = os.path.join(os.environ['SystemRoot'], 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    subprocess.run([shell, '-NoProfile', '-NonInteractive', '-Command', "$ErrorActionPreference='Stop';" + script], check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


def next_target(hours, minutes, period, now=None):
    now = now or datetime.now()
    h, m = int(hours), int(minutes)
    if not 1 <= h <= 12 or not 0 <= m <= 59 or period not in ('AM', 'PM'):
        raise ValueError('Hour: 01-12, minute: 00-59')
    target = now.replace(hour=h % 12 + (12 if period == 'PM' else 0), minute=m, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def gpu_adapters():
    """Map hardware DXGI adapter LUIDs to names; exclude software renderers."""
    class LUID(ctypes.Structure):
        _fields_=[('low',ctypes.c_uint32),('high',ctypes.c_int32)]
    class DESC(ctypes.Structure):
        _fields_=[('name',ctypes.c_wchar*128),('vendor',ctypes.c_uint32),('device',ctypes.c_uint32),('subsystem',ctypes.c_uint32),('revision',ctypes.c_uint32),('video',ctypes.c_size_t),('system',ctypes.c_size_t),('shared',ctypes.c_size_t),('luid',LUID),('flags',ctypes.c_uint32)]
    factory=ctypes.c_void_p()
    result={}
    def method(pointer,index,restype,*args):
        table=ctypes.cast(pointer,ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(restype,ctypes.c_void_p,*args)(table[index])
    try:
        dxgi=ctypes.WinDLL('dxgi')
        dxgi.CreateDXGIFactory1.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_void_p)]
        dxgi.CreateDXGIFactory1.restype=ctypes.c_long
        iid=(ctypes.c_ubyte*16).from_buffer_copy(uuid.UUID('770aae78-f26f-4dba-a829-253c83d1b387').bytes_le)
        if dxgi.CreateDXGIFactory1(ctypes.byref(iid),ctypes.byref(factory))<0:return result
        enum=method(factory,12,ctypes.c_long,ctypes.c_uint,ctypes.POINTER(ctypes.c_void_p))
        for index in range(32):
            adapter=ctypes.c_void_p()
            if enum(factory,index,ctypes.byref(adapter))<0:break
            try:
                desc=DESC()
                if method(adapter,10,ctypes.c_long,ctypes.POINTER(DESC))(adapter,ctypes.byref(desc))>=0 and not desc.flags&2:
                    key=f'0x{desc.luid.high&0xffffffff:08x}_0x{desc.luid.low:08x}'
                    result[key]=desc.name
            finally:method(adapter,2,ctypes.c_ulong)(adapter)
    except (OSError,ValueError):pass
    finally:
        if factory:method(factory,2,ctypes.c_ulong)(factory)
    return result


def monitor_script():
    adapters=gpu_adapters()
    entries=["'%s'='%s'" % (key,name.replace("'","''")) for key,name in adapters.items()]
    return '$knownAdapters=@{'+ ';'.join(entries)+'}\n'+MONITOR_SCRIPT


# A persistent background sampler uses Windows performance data, without network metrics.
MONITOR_SCRIPT = r"""
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$ErrorActionPreference='Stop'
$video=@(); try {$video=@(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name)} catch {}
$models=@{}; try {Get-CimInstance Win32_DiskDrive | ForEach-Object {$models[[string]$_.Index]=$_.Model}} catch {}
while ($true) {
 $items=@()
 try {$cpu=Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'"; $items+=@{label='CPU';value=[double]$cpu.PercentProcessorTime;detail='CPU usage'}} catch {$items+=@{label='CPU';value=$null;detail='CPU counter unavailable'}}
 try {$mem=Get-CimInstance Win32_OperatingSystem; $used=100*(1-[double]$mem.FreePhysicalMemory/[double]$mem.TotalVisibleMemorySize); $items+=@{label='RAM';value=$used;detail=('{0:N1} / {1:N1} GB' -f (($mem.TotalVisibleMemorySize-$mem.FreePhysicalMemory)/1MB),($mem.TotalVisibleMemorySize/1MB))}} catch {$items+=@{label='RAM';value=$null;detail='Memory counter unavailable'}}
 try {Get-CimInstance Win32_PerfFormattedData_PerfDisk_PhysicalDisk | Where-Object {$_.Name -ne '_Total'} | Sort-Object Name | ForEach-Object {
  $index=($_.Name -split ' ')[0]; $active=[math]::Max(0,[math]::Min(100,100-[double]$_.PercentIdleTime))
  $items+=@{label=('D'+$index);value=$active;detail=('Disk '+$_.Name+' - '+$models[$index]+' - active time')}
 }} catch {}
 foreach ($diskId in ($models.Keys | Sort-Object)) {
  if (-not ($items | Where-Object {$_.label -eq ('D'+$diskId)})) {$items+=@{label=('D'+$diskId);value=$null;detail=($models[$diskId]+' - disk counter unavailable')}}
 }
 $gpu=@(); try {$gpu=@(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine)} catch {}
 $physical=@{}
 foreach ($id in $knownAdapters.Keys) {$physical[$id]=@{}}
 foreach ($engine in $gpu) {
  if ($engine.Name -match 'luid_([^_]+_[^_]+)_phys_(\d+)_eng_(\d+)_engtype_(.+)$') {
   $id=$Matches[1]; $type=$Matches[2]+'_'+$Matches[3]+'_'+$Matches[4]
   if ($knownAdapters.Count -gt 0 -and -not $knownAdapters.ContainsKey($id)) {continue}
   if (-not $physical.ContainsKey($id)) {$physical[$id]=@{}}
   if (-not $physical[$id].ContainsKey($type)) {$physical[$id][$type]=0.0}
   $physical[$id][$type]+=[double]$engine.UtilizationPercentage
  }
 }
 $gpuIndex=0
 foreach ($id in ($physical.Keys | Sort-Object)) {
  $usage=$null
  if ($physical[$id].Count -gt 0) {$usage=[math]::Min(100,($physical[$id].Values | Measure-Object -Maximum).Maximum)}
  $items+=@{label=('G'+$gpuIndex);value=$usage;detail=('GPU '+$gpuIndex+' - '+$knownAdapters[$id]+' - busiest engine')}
  $gpuIndex++
 }
 for ($i=0;$i -lt $video.Count;$i++) {if (-not ($items | Where-Object {$_.label -eq ('G'+$i)})) {$items+=@{label=('G'+$i);value=$null;detail='GPU usage counter unavailable'}}}
 [Console]::WriteLine((ConvertTo-Json -InputObject @($items) -Compress -Depth 4))
 [Console]::Out.Flush()
 Start-Sleep -Seconds 3
}
"""


def battery_status():
    """Read battery state without disabling Windows battery devices."""
    class STATUS(ctypes.Structure):
        _fields_=[('ac',ctypes.c_ubyte),('flags',ctypes.c_ubyte),('percent',ctypes.c_ubyte),('saver',ctypes.c_ubyte),('remaining',ctypes.c_uint32),('full',ctypes.c_uint32)]
    state=STATUS()
    api=ctypes.WinDLL('kernel32',use_last_error=True)
    api.GetSystemPowerStatus.argtypes=[ctypes.POINTER(STATUS)]
    if not api.GetSystemPowerStatus(ctypes.byref(state)):
        return dict(label='BAT',value=None,ac=None,detail='Battery status unavailable')
    present=state.flags!=255 and not state.flags&128
    value=state.percent if present and state.percent<=100 else None
    detail='No battery' if state.flags!=255 and state.flags&128 else 'Charging' if state.flags!=255 and state.flags&8 else 'Plugged in' if state.ac==1 else 'On battery' if state.ac==0 else 'Battery status unknown'
    return dict(label='BAT',value=value,ac=None if state.ac==255 else state.ac==1,detail=detail)


class SystemMonitor:
    def __init__(self):
        self.latest = ([dict(label='CPU',value=None,detail='CPU usage'),dict(label='RAM',value=None,detail='Memory usage')], None)
        self.stop_event = threading.Event()
        self.process = None
        self.thread=threading.Thread(target=self.sample,daemon=True)
        self.thread.start()

    def sample(self):
        shell=os.path.join(os.environ['SystemRoot'],'System32','WindowsPowerShell','v1.0','powershell.exe')
        encoded=base64.b64encode(monitor_script().encode('utf-16le')).decode('ascii')
        while not self.stop_event.is_set():
            try:
                self.process=subprocess.Popen([shell,'-NoProfile','-NonInteractive','-EncodedCommand',encoded],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',creationflags=subprocess.CREATE_NO_WINDOW)
                if self.stop_event.is_set():
                    self.process.terminate()
                    break
                for line in self.process.stdout:
                    if self.stop_event.is_set(): break
                    try:
                        data=json.loads(line)
                        if isinstance(data,list) and data: self.latest=(data,time.monotonic())
                    except (ValueError,TypeError): pass
            except OSError:
                pass
            finally:
                if self.process:
                    if self.process.poll() is None: self.process.terminate()
                    self.process.wait()
                    if self.process.stdout: self.process.stdout.close()
            if not self.stop_event.is_set():
                self.latest=([dict(item,value=None) for item in self.latest[0]],None)
                self.stop_event.wait(3)

    def close(self):
        self.stop_event.set()
        if self.process and self.process.poll() is None:
            self.process.terminate()


class TimeField(tk.Frame):
    def __init__(self, parent, variable, low, high):
        super().__init__(parent, bg='#102131')
        self.variable, self.low, self.high = variable, low, high
        self.entry = tk.Entry(self, textvariable=variable, width=2, justify='center', font=('Segoe UI',17,'bold'), bg='#102131', fg='#e0f2ff', insertbackground='#80cafa', relief='flat', highlightthickness=0)
        self.entry.pack(side='left')
        arrows = tk.Canvas(self,width=13,height=32,bg='#102131',highlightthickness=0,cursor='hand2')
        arrows.pack(side='left',padx=(1,0))
        for direction, y in ((1,8),(-1,24)):
            tag = 'up' if direction==1 else 'down'
            arrows.create_rectangle(0,y-7,13,y+7,fill='#19374c',outline='',tags=tag)
            points = (4,y+2,9,y+2,6.5,y-2) if direction==1 else (4,y-2,9,y-2,6.5,y+2)
            arrows.create_polygon(*points,fill='#83bad9',outline='',tags=(tag,tag+'-icon'))
            arrows.tag_bind(tag,'<Button-1>',lambda event,d=direction:self.step(d))
            arrows.tag_bind(tag,'<Enter>',lambda event,t=tag:arrows.itemconfigure(t+'-icon',fill='#e2f6ff'))
            arrows.tag_bind(tag,'<Leave>',lambda event,t=tag:arrows.itemconfigure(t+'-icon',fill='#83bad9'))
        self.entry.bind('<Up>',lambda event:self.step(1))
        self.entry.bind('<Down>',lambda event:self.step(-1))
        self.entry.bind('<FocusOut>',lambda event:self.normalize())

    def normalize(self):
        try: value=int(self.variable.get())
        except ValueError: return
        if self.low<=value<=self.high:
            self.variable.set(f'{value:02}')

    def step(self,direction):
        try: value=int(self.variable.get())
        except ValueError: value=self.low
        value=self.low+(value-self.low+direction)%(self.high-self.low+1)
        self.variable.set(f'{value:02}')
        return 'break'


class UsageAlerts:
    THRESHOLD=95
    RESET=85
    HOLD_SECONDS=6

    def __init__(self):
        self.started={}
        self.active=set()
        self.last_sample=None

    def update(self,items,sample_at=None,now=None):
        items=[item for item in items if item['label']!='BAT']
        now=time.monotonic() if now is None else now
        if sample_at is None or now-sample_at>5:
            self.started.clear();self.active.clear();self.last_sample=None
            return set(),False
        if self.last_sample is not None and sample_at<=self.last_sample:
            return self.active.copy(),False
        if self.last_sample is not None and sample_at-self.last_sample>5:
            self.started.clear();self.active.clear()
        self.last_sample=sample_at
        now=sample_at
        live={item['label'] for item in items}
        self.active.intersection_update(live)
        self.started={key:value for key,value in self.started.items() if key in live}
        alarm=False
        for item in items:
            key=item['label']
            try:value=float(item['value'])
            except (ValueError,TypeError,KeyError):value=None
            if value is None or not math.isfinite(value) or value<=self.RESET:
                self.active.discard(key);self.started.pop(key,None)
            elif value>=self.THRESHOLD:
                self.started.setdefault(key,now)
                if now-self.started[key]>=self.HOLD_SECONDS and key not in self.active:
                    self.active.add(key);alarm=True
            elif key not in self.active:
                self.started.pop(key,None)
        return self.active.copy(),alarm


def play_usage_alert():
    try:winsound.Beep(1100,120)
    except RuntimeError:
        try:winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except RuntimeError:pass


SYSTEM_APP_NAMES=frozenset(('explorer.exe','taskmgr.exe','systemsettings.exe','applicationframehost.exe','shellexperiencehost.exe','startmenuexperiencehost.exe','searchhost.exe','searchapp.exe','runtimebroker.exe','sihost.exe','ctfmon.exe','textinputhost.exe','securityhealthsystray.exe','securityhealthservice.exe','sechealthui.exe','msmpeng.exe','smartscreen.exe','consent.exe','dwm.exe','winlogon.exe','wininit.exe','csrss.exe','lsass.exe','services.exe','svchost.exe','widgets.exe'))


def can_end_process(path,pid,same_user,critical,self_path=None):
    if not path or pid==os.getpid() or not same_user or critical:return False
    path=os.path.normcase(os.path.abspath(path))
    own=os.path.normcase(os.path.abspath(self_path or sys.executable))
    windows=os.path.normcase(os.path.abspath(os.environ.get('SystemRoot',r'C:\Windows')))
    if path==own or path==windows or path.startswith(windows+os.sep):return False
    if os.path.basename(path).lower() in SYSTEM_APP_NAMES:return False
    if '\\windowsapps\\microsoft.windows.' in path or '\\windowsapps\\microsoftwindows.' in path:return False
    return True


def process_snapshot():
    class ENTRY(ctypes.Structure):
        _fields_=[('size',ctypes.c_uint32),('usage',ctypes.c_uint32),('pid',ctypes.c_uint32),('heap',ctypes.c_size_t),('module',ctypes.c_uint32),('threads',ctypes.c_uint32),('parent',ctypes.c_uint32),('priority',ctypes.c_long),('flags',ctypes.c_uint32),('name',ctypes.c_wchar*260)]
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes=[ctypes.c_uint32,ctypes.c_uint32];kernel.CreateToolhelp32Snapshot.restype=ctypes.c_void_p
    kernel.Process32FirstW.argtypes=[ctypes.c_void_p,ctypes.POINTER(ENTRY)]
    kernel.Process32NextW.argtypes=[ctypes.c_void_p,ctypes.POINTER(ENTRY)]
    kernel.CloseHandle.argtypes=[ctypes.c_void_p]
    handle=kernel.CreateToolhelp32Snapshot(2,0)
    if handle==ctypes.c_void_p(-1).value:raise ctypes.WinError(ctypes.get_last_error())
    result=[]
    try:
        entry=ENTRY();entry.size=ctypes.sizeof(entry)
        if not kernel.Process32FirstW(handle,ctypes.byref(entry)):raise ctypes.WinError(ctypes.get_last_error())
        while True:
            result.append(dict(pid=entry.pid,parent=entry.parent,name=entry.name))
            if not kernel.Process32NextW(handle,ctypes.byref(entry)):break
    finally:kernel.CloseHandle(handle)
    return result


def protected_processes(entries,current=None):
    current=os.getpid() if current is None else current
    parents={item['pid']:item['parent'] for item in entries}
    protected={current}
    pid=current
    while parents.get(pid) and parents[pid] not in protected:
        pid=parents[pid];protected.add(pid)
    children={current}
    while True:
        added={item['pid'] for item in entries if item['parent'] in children}-children
        if not added:break
        children.update(added)
    return protected|children|{0,4}


def service_process_ids():
    class STATUS(ctypes.Structure):
        _fields_=[(name,ctypes.c_uint32) for name in ('type','state','controls','exit','specific','checkpoint','wait','pid','flags')]
    class ENTRY(ctypes.Structure):
        _fields_=[('name',ctypes.c_wchar_p),('display',ctypes.c_wchar_p),('status',STATUS)]
    api=ctypes.WinDLL('advapi32',use_last_error=True)
    api.OpenSCManagerW.argtypes=[ctypes.c_wchar_p,ctypes.c_wchar_p,ctypes.c_uint32];api.OpenSCManagerW.restype=ctypes.c_void_p
    api.CloseServiceHandle.argtypes=[ctypes.c_void_p]
    api.EnumServicesStatusExW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p,ctypes.c_uint32,ctypes.POINTER(ctypes.c_uint32),ctypes.POINTER(ctypes.c_uint32),ctypes.POINTER(ctypes.c_uint32),ctypes.c_wchar_p]
    handle=api.OpenSCManagerW(None,None,4)
    if not handle:raise OSError('Cannot inspect Windows services; no processes were ended')
    result=set();resume=ctypes.c_uint32()
    try:
        while True:
            buffer=ctypes.create_string_buffer(256*1024)
            needed=ctypes.c_uint32();count=ctypes.c_uint32()
            okay=api.EnumServicesStatusExW(handle,0,0x30,3,buffer,len(buffer),ctypes.byref(needed),ctypes.byref(count),ctypes.byref(resume),None)
            if not okay and ctypes.get_last_error()!=234:raise ctypes.WinError(ctypes.get_last_error())
            entries=ctypes.cast(buffer,ctypes.POINTER(ENTRY))
            result.update(entries[index].status.pid for index in range(count.value) if entries[index].status.pid)
            if okay:break
    finally:api.CloseServiceHandle(handle)
    return result


def duration_seconds(hours, minutes):
    hours, minutes = int(hours), int(minutes)
    if not 0 <= hours <= 23 or not 0 <= minutes <= 59 or (hours == 0 and minutes == 0):
        raise ValueError('Enter a duration between 1 minute and 23:59.')
    return hours * 3600 + minutes * 60


def target_today(hours, minutes, period, now):
    target = next_target(hours, minutes, period, now)
    if target.date() != now.date():
        raise ValueError('That time has passed today. Use Duration instead.')
    return target


def visible_user_windows():
    """Only show visible, titled windows outside system locations."""
    from ctypes import wintypes as w
    user = ctypes.WinDLL('user32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user.EnumWindows.argtypes = [callback_type, w.LPARAM]
    user.IsWindowVisible.argtypes = [w.HWND]
    user.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    kernel.IsProcessCritical.argtypes = [w.HANDLE, ctypes.POINTER(w.BOOL)]
    protected = protected_processes(process_snapshot()) | service_process_ids()
    result = []
    @callback_type
    def visit(hwnd, unused):
        if not user.IsWindowVisible(hwnd):
            return True
        title = ctypes.create_unicode_buffer(512)
        if not user.GetWindowTextW(hwnd, title, len(title)):
            return True
        pid = w.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in protected:
            return True
        proc = kernel.OpenProcess(0x1000, False, pid.value)
        if not proc:
            return True
        try:
            path = ctypes.create_unicode_buffer(32768)
            size = w.DWORD(len(path))
            critical = w.BOOL(1)
            if (kernel.IsProcessCritical(proc, ctypes.byref(critical))
                    and kernel.QueryFullProcessImageNameW(proc, 0, path, ctypes.byref(size))
                    and can_end_process(path.value, pid.value, True, bool(critical.value))):
                result.append((hwnd, pid.value, title.value, path.value))
        finally:
            kernel.CloseHandle(proc)
        return True
    if not user.EnumWindows(visit, 0):
        raise OSError('Could not list windows.')
    return sorted(result,key=lambda r:r[2].casefold())


def request_normal_close(selected):
    from ctypes import wintypes as w
    if selected not in visible_user_windows():
        return False
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    return bool(user.PostMessageW(selected[0], 0x0010, 0, 0))  # WM_CLOSE, never TerminateProcess


class GadgetWindowGuard:
    """Keep native minimize/maximize/resize commands out of the gadget window."""
    class POINT(ctypes.Structure):
        _fields_=[('x',ctypes.c_long),('y',ctypes.c_long)]
    class STYLESTRUCT(ctypes.Structure):
        _fields_=[('old',ctypes.c_uint32),('new',ctypes.c_uint32)]
    class WINDOWPOS(ctypes.Structure):
        _fields_=[('hwnd',ctypes.c_void_p),('after',ctypes.c_void_p),('x',ctypes.c_int),('y',ctypes.c_int),('cx',ctypes.c_int),('cy',ctypes.c_int),('flags',ctypes.c_uint)]

    def __init__(self,widget,size):
        self.size=size
        self.enabled=True
        self.errors=[]
        self.user=ctypes.WinDLL('user32',use_last_error=True)
        self.common=ctypes.WinDLL('comctl32',use_last_error=True)
        self.user.GetAncestor.argtypes=[ctypes.c_void_p,ctypes.c_uint]
        self.user.GetAncestor.restype=ctypes.c_void_p
        self.hwnd=self.user.GetAncestor(widget.winfo_id(),2)
        self.user.GetWindowLongPtrW.argtypes=[ctypes.c_void_p,ctypes.c_int]
        self.user.GetWindowLongPtrW.restype=ctypes.c_ssize_t
        self.user.SetWindowLongPtrW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_ssize_t]
        self.user.SetWindowLongPtrW.restype=ctypes.c_ssize_t
        self.user.SetWindowPos.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_uint]
        self.user.ShowWindow.argtypes=[ctypes.c_void_p,ctypes.c_int]
        for name in ('IsIconic','IsZoomed','IsWindowVisible'):
            getattr(self.user,name).argtypes=[ctypes.c_void_p]
        self.user.PostMessageW.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_size_t,ctypes.c_ssize_t]
        prototype=ctypes.WINFUNCTYPE(ctypes.c_ssize_t,ctypes.c_void_p,ctypes.c_uint,ctypes.c_size_t,ctypes.c_ssize_t,ctypes.c_size_t,ctypes.c_size_t)
        self.callback=prototype(self.dispatch)
        self.common.DefSubclassProc.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_size_t,ctypes.c_ssize_t]
        self.common.DefSubclassProc.restype=ctypes.c_ssize_t
        self.common.SetWindowSubclass.argtypes=[ctypes.c_void_p,prototype,ctypes.c_size_t,ctypes.c_size_t]
        self.common.RemoveWindowSubclass.argtypes=[ctypes.c_void_p,prototype,ctypes.c_size_t]
        style=self.user.GetWindowLongPtrW(self.hwnd,-16)&~(0x20000|0x10000|0x40000)
        self.user.SetWindowLongPtrW(self.hwnd,-16,style)
        extended=(self.user.GetWindowLongPtrW(self.hwnd,-20)|0x80)&~0x40000
        self.user.SetWindowLongPtrW(self.hwnd,-20,extended)
        if not self.common.SetWindowSubclass(self.hwnd,self.callback,1,0):
            raise ctypes.WinError(ctypes.get_last_error())
        # Pin only this compact gadget, leaving focus and other windows alone.
        self.pin(frame_changed=True)

    def pin(self,frame_changed=False):
        # HWND_TOPMOST; NOSIZE | NOMOVE | NOACTIVATE.
        return self.user.SetWindowPos(self.hwnd,ctypes.c_void_p(-1),0,0,0,0,0x13|(0x20 if frame_changed else 0))

    def restore_visibility(self):
        if not self.enabled:
            return
        if self.user.IsIconic(self.hwnd) or self.user.IsZoomed(self.hwnd) or not self.user.IsWindowVisible(self.hwnd):
            self.user.ShowWindow(self.hwnd,4)  # SW_SHOWNOACTIVATE
            self.pin()
        elif not (self.user.GetWindowLongPtrW(self.hwnd,-20)&0x8):
            self.pin()

    def dispatch(self,hwnd,message,wparam,lparam,subclass,reference):
        try:
            if self.enabled:
                if message==0x0112 and wparam&0xfff0 in (0xf020,0xf030,0xf000):return 0
                if message==0x007c and ctypes.c_ssize_t(wparam).value==-16 and lparam:
                    styles=ctypes.cast(lparam,ctypes.POINTER(self.STYLESTRUCT)).contents
                    styles.new &= ~(0x20000000|0x01000000|0x20000|0x10000|0x40000)
                if message==0x0046 and lparam:
                    position=ctypes.cast(lparam,ctypes.POINTER(self.WINDOWPOS)).contents
                    position.flags &= ~0x80
                    if position.x<=-30000 or position.y<=-30000:position.flags|=2
                    if not position.flags&1:position.cx,position.cy=self.size
                elif message==0x0024 and lparam:
                    points=ctypes.cast(lparam,ctypes.POINTER(self.POINT))
                    for index in (1,3,4):points[index].x,points[index].y=self.size
                    return 0
                elif (message==0x0005 and wparam in (1,2)) or (message==0x0018 and not wparam):
                    self.user.PostMessageW(hwnd,0x8055,0,0)
                elif message==0x8055:
                    self.restore_visibility()
                    return 0
        except Exception as error:
            self.errors.append(str(error))
        return self.common.DefSubclassProc(hwnd,message,wparam,lparam)

    def detach(self):
        if self.enabled:
            self.enabled=False
            self.common.RemoveWindowSubclass(self.hwnd,self.callback,1)


class PowerTimer(tk.Tk):
    BG = '#102131'

    def __init__(self):
        super().__init__()
        self.demo='--demo' in sys.argv
        self.title('Kasit AI Power Timer 1.1' + (' — DEMO' if self.demo else ''))
        self.geometry('190x220+80+80')
        self.overrideredirect(True)
        self.attributes('-toolwindow',True)
        self.resizable(False, False)
        self.minsize(190,220)
        self.maxsize(190,220)
        icon=os.path.join(getattr(sys,'_MEIPASS',os.path.dirname(os.path.abspath(__file__))),'app.ico')
        if os.path.exists(icon): self.iconbitmap(default=icon)
        self.configure(bg='#ff00ff')
        self.attributes('-transparentcolor', '#ff00ff')
        self._closing=False
        self._close_requested=False
        self.deadline = None
        self.action = None
        self.busy = False
        self.result = None
        self.mono_end=None
        self.warning=None
        self.warning_started=None
        self.last_tick=None
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.skin = tk.Canvas(self, width=190, height=220, bg='#ff00ff', highlightthickness=0, cursor='fleur')
        self.skin.place(x=0,y=0)
        def rounded(x1,y1,x2,y2,r,**options):
            return self.skin.create_polygon(x1+r,y1,x2-r,y1,x2,y1,x2,y1+r,x2,y2-r,x2,y2,x2-r,y2,x1+r,y2,x1,y2,x1,y2-r,x1,y1+r,x1,y1,smooth=True,splinesteps=24,tags='shell',**options)
        rounded(9,10,267,267,24,fill='#07121b',outline='')
        rounded(3,3,261,261,23,fill='#1b3549',outline='#60869e',width=2)
        rounded(9,9,255,255,19,fill=self.BG,outline='#294c64',width=1)
        self.skin.create_line(29,44,235,44,fill='#2e526d')
        self.skin.create_text(125,27,text='KASIT  /  POWER',fill='#bce2f7',font=('Segoe UI',10,'bold'))
        self.skin.create_oval(224,13,252,41,fill='#284758',outline='',tags='close')
        self.skin.create_text(238,26,text='×',fill='#e8f7ff',font=('Segoe UI',13,'bold'),tags='close')
        self.skin.tag_bind('close','<Button-1>',self.request_close)
        self.skin.tag_bind('close','<Enter>',lambda event:self.skin.configure(cursor='arrow'))
        self.skin.tag_bind('close','<Leave>',lambda event:self.skin.configure(cursor='fleur'))
        self.skin.bind('<ButtonPress-1>',self.drag_start)
        self.skin.bind('<B1-Motion>',self.drag_move)
        self.hint = tk.StringVar(value='نمایشی؛ بدون خاموشی' if self.demo else 'مدت یا ساعت مقصد را انتخاب کن')
        self.hint_item = self.skin.create_text(132,65,text=self.hint.get(),fill='#7fa8c2',font=('Segoe UI',8))
        self.hint.trace_add('write',lambda *args:self.skin.itemconfigure(self.hint_item,text=self.hint.get()))
        self.skin.scale('all',0,0,0.70,0.70)
        self.skin.scale('shell',0,0,1,220/190)
        self.widget_height=220
        self.content = tk.Frame(self,bg=self.BG)
        self.content.place(x=10,y=56,width=166,height=104)
        self.setup_panel = tk.Frame(self.content, bg=self.BG)
        self.setup_panel.pack(fill='both', expand=True)
        self.timer_mode=tk.StringVar(value='مدت')
        selector=tk.OptionMenu(self.setup_panel,self.timer_mode,'مدت','ساعت مقصد')
        selector.configure(bg='#19374c',fg='white',highlightthickness=0,font=('Segoe UI',8),padx=5,pady=0)
        selector.pack()
        self.clock_hint=tk.StringVar()
        tk.Label(self.setup_panel,textvariable=self.clock_hint,bg=self.BG,fg='#a6d5f0',font=('Segoe UI',7)).pack()
        timebar=tk.Frame(self.setup_panel,bg=self.BG);timebar.pack()
        self.hours=tk.StringVar(value='01')
        self.minutes=tk.StringVar(value='00')
        self.period=tk.StringVar(value='AM')
        self.hours_field=TimeField(timebar,self.hours,0,23);self.hours_field.pack(side='left')
        tk.Label(timebar,text=':',bg=self.BG,fg='white').pack(side='left')
        TimeField(timebar,self.minutes,0,59).pack(side='left')
        self.period_button=tk.Button(timebar,textvariable=self.period,command=self.toggle_period,bg='#19374c',fg='white',font=('Segoe UI',7),width=3)
        self.timer_mode.trace_add('write',self.sync_timer_mode)
        buttons=tk.Frame(self.setup_panel,bg=self.BG);buttons.pack(pady=1)
        if self.demo:
            tk.Button(buttons,text='نمایش ۱۵ث',command=lambda:self.start('shutdown',15),bg='#327eb5',fg='white',relief='flat',width=10).pack(side='left')
            tk.Button(buttons,text='برنامه‌ها',command=self.request_cleanup,bg='#36536c',fg='white',relief='flat',width=8).pack(side='left')
        else:
            for label, action, color in [('خاموشی','shutdown','#b44760'),('خواب','sleep','#327eb5')]:
                tk.Button(buttons,text=label,command=lambda a=action:self.start(a),bg=color,fg='white',relief='flat',width=8).pack(side='left',padx=2)
        self.running_panel = tk.Frame(self.content, bg=self.BG)
        self.remaining = tk.StringVar(value='00:00:00')
        tk.Label(self.running_panel, textvariable=self.remaining, bg=self.BG, fg='#d8f2ff', font=('Segoe UI',20,'bold')).pack(pady=(5,10))
        self.cancel_button = tk.Button(self.running_panel, text='Cancel', command=self.cancel, bg='#36536c', fg='white', relief='flat', font=('Segoe UI',10,'bold'), width=13, pady=4)
        self.cancel_button.pack()
        self.usage_alerts=UsageAlerts()
        self.monitor=SystemMonitor()
        self.monitor_view=tk.Canvas(self,width=168,height=48,bg=self.BG,highlightthickness=0)
        self.monitor_view.place(x=9,y=161)
        self.monitor_signature=None
        self.metric_items=[]
        self.metric_details=[]
        self.tooltip=None
        self.charge_enabled=False
        self.charge_notified=None
        self.charge_limit=tk.StringVar(value='80')
        self.charge_panel=tk.Frame(self,bg=self.BG)
        self.charge_panel.place(x=10,y=212,width=168,height=33)
        tk.Label(self.charge_panel,text='درصد باتری',bg=self.BG,fg='#d2e9f5',font=('Tahoma',9,'bold')).place(x=95,y=5,width=73)
        validate=(self.register(lambda value:value=='' or (value.isdecimal() and len(value)<=3 and 0<=int(value)<=100)),'%P')
        self.charge_entry=tk.Entry(self.charge_panel,textvariable=self.charge_limit,validate='key',validatecommand=validate,justify='center',font=('Segoe UI',10,'bold'),bg='#19374c',fg='#e0f2ff',insertbackground='white',relief='flat',width=3)
        self.charge_entry.place(x=52,y=2,width=39,height=25)
        self.charge_entry.bind('<FocusOut>',lambda event:self.normalize_charge_limit())
        self.charge_limit.trace_add('write',lambda *args:setattr(self,'charge_notified',None))
        self.charge_switch=tk.Canvas(self.charge_panel,width=48,height=24,bg=self.BG,highlightthickness=0,cursor='hand2',takefocus=True)
        self.charge_switch.place(x=0,y=3)
        self.charge_switch.bind('<Button-1>',self.toggle_charge)
        self.charge_switch.bind('<space>',self.toggle_charge)
        self.charge_switch.bind('<Return>',self.toggle_charge)
        self.draw_charge_switch()
        self.protocol('WM_DELETE_WINDOW',self.close)
        self.window_guard=None
        self.bind('<Map>',self.window_mapped,add='+')
        self.after_idle(self.install_window_guard)
        self.after(150,self.watch_window_guard)
        self.after(250,self.update_monitor)
        self.after(100,self.tick)

    def window_mapped(self,event):
        if event.widget is self and not self._closing:
            self.after_idle(self.install_window_guard)

    def install_window_guard(self):
        if self._closing:return
        # Tk finalizes/recreates its wrapper while mapping the root.
        self.update_idletasks()
        user=ctypes.WinDLL('user32')
        user.GetAncestor.argtypes=[ctypes.c_void_p,ctypes.c_uint]
        user.GetAncestor.restype=ctypes.c_void_p
        hwnd=user.GetAncestor(self.winfo_id(),2)
        if self.window_guard and self.window_guard.hwnd==hwnd:return
        if self.window_guard:self.window_guard.detach()
        self.window_guard=GadgetWindowGuard(self,(190,self.widget_height))

    def watch_window_guard(self):
        if self._closing:return
        guard=self.window_guard
        if guard:
            guard.restore_visibility()
        else:
            self.install_window_guard()
        self.after(150,self.watch_window_guard)

    def set_gadget_size(self,height):
        if self.window_guard:self.window_guard.size=(190,height)
        self.minsize(1,1)
        self.maxsize(190,height)
        self.minsize(190,height)
        self.geometry(f'190x{height}')

    def update_monitor(self):
        if self._closing: return
        battery=battery_status()
        items,sample_at=self.monitor.latest
        if sample_at is None or time.monotonic()-sample_at>5:
            items=[dict(item,value=None) for item in items]
        self.render_monitor(items,sample_at)
        self.check_battery_alert(battery)
        self.after(1000,self.update_monitor)

    def check_battery_alert(self,battery):
        value,ac=battery['value'],battery['ac']
        if not self.charge_enabled or value is None or ac is None:return
        try:limit=int(self.charge_limit.get())
        except ValueError:return
        if not 0<=limit<=100:return
        # A new cable state or threshold arms a new alert, without repeated popups.
        key=(ac,limit)
        if self.charge_notified is not None and self.charge_notified!=key:
            self.charge_notified=None
        reached=value>=limit if ac else value<=limit
        if reached and self.charge_notified!=key:
            self.charge_notified=key
            threading.Thread(target=play_usage_alert,daemon=True).start()
            instruction='کابل شارژر را جدا کنید.' if ac else 'باتری نیاز به شارژ دارد. شارژر را وصل کنید.'
            messagebox.showinfo('درصد باتری',f'شارژ باتری {value}٪ است.\n{instruction}',parent=self)

    def normalize_charge_limit(self):
        try:value=int(self.charge_limit.get())
        except ValueError:value=80
        value=str(max(0,min(100,value)))
        if self.charge_limit.get()!=value:self.charge_limit.set(value)

    def toggle_charge(self,event=None):
        self.normalize_charge_limit()
        self.charge_enabled=not self.charge_enabled
        self.charge_notified=None
        self.draw_charge_switch()
        return 'break'

    def draw_charge_switch(self):
        canvas=self.charge_switch
        canvas.delete('all')
        color='#39bda0' if self.charge_enabled else '#36536c'
        canvas.create_line(13,12,35,12,fill=color,width=22,capstyle='round')
        x=35 if self.charge_enabled else 13
        canvas.create_oval(x-8,4,x+8,20,fill='#e6f5ff',outline='')
        if self.charge_enabled:canvas.create_text(x,12,text='✓',fill='#168a70',font=('Segoe UI',9,'bold'))

    def render_monitor(self,items,sample_at=None):
        warned,alarm=self.usage_alerts.update(items,sample_at)
        if alarm:threading.Thread(target=play_usage_alert,daemon=True).start()
        signature=tuple(item['label'] for item in items)
        if signature!=self.monitor_signature:
            self.hide_tooltip()
            # Delete Tcl callbacks as well as Canvas items when hardware changes.
            for index in range(len(self.metric_items)):
                tag=f'metric{index}'
                for sequence in ('<Enter>','<Leave>','<Double-Button-1>'):
                    command=self.metric_items[index].get(sequence)
                    if command: self.monitor_view.tag_unbind(tag,sequence,command)
            self.monitor_view.delete('all')
            self.metric_items=[]
            self.metric_details=['']*len(items)
            rows=max(1,math.ceil(len(items)/4))
            height=164+rows*46+42
            self.charge_panel.place_configure(y=164+rows*46)
            self.skin.scale('shell',0,0,1,height/self.widget_height)
            self.widget_height=height
            self.set_gadget_size(height)
            self.skin.configure(height=height)
            self.monitor_view.configure(height=rows*46)
            for index,item in enumerate(items):
                x=21+(index%4)*42; y=17+(index//4)*46
                tag=f'metric{index}'
                label=item['label']
                color='#61dfac' if label=='BAT' else '#6bc7f0' if label=='CPU' else '#8ca8f3' if label=='RAM' else '#7bcdb3' if label.startswith('D') else '#c296ef'
                self.monitor_view.create_oval(x-14,y-14,x+14,y+14,outline='#28475c',width=3,tags=tag)
                arc=self.monitor_view.create_arc(x-14,y-14,x+14,y+14,start=90,extent=0,style='arc',outline=color,width=3,tags=tag)
                value_text=self.monitor_view.create_text(x,y,text='--',fill='#d2e9f5',font=('Segoe UI',7,'bold'),tags=tag)
                prefix='Disk' if label.startswith('D') else 'GPU' if label.startswith('G') else None
                if prefix:
                    count=sum(other['label'].startswith(label[0]) for other in items)
                    label=prefix+(label[1:] if count>1 else '')
                self.monitor_view.create_text(x,y+23,text=label,fill='#8fb2c9',font=('Segoe UI',7),tags=tag)
                enter=self.monitor_view.tag_bind(tag,'<Enter>',lambda event,i=index:self.show_tooltip(event,self.metric_details[i]))
                leave=self.monitor_view.tag_bind(tag,'<Leave>',lambda event:self.hide_tooltip())
                double=self.monitor_view.tag_bind(tag,'<Double-Button-1>',self.request_cleanup) if item['label']!='BAT' else None
                self.metric_items.append(dict(arc=arc,text=value_text,color=color,**{'<Enter>':enter,'<Leave>':leave,'<Double-Button-1>':double}))
            self.monitor_signature=signature
        for index,item in enumerate(items):
            value=item.get('value')
            try:
                value=float(value) if value is not None else None
                if value is not None and not math.isfinite(value): value=None
            except (ValueError,TypeError): value=None
            if value is not None: value=max(0,min(100,value))
            drawing=self.metric_items[index]
            color='#ff5967' if item['label'] in warned else drawing['color']
            self.monitor_view.itemconfigure(drawing['arc'],outline=color,extent=0 if value is None else -min(359.9,value*3.6))
            self.monitor_view.itemconfigure(drawing['text'],fill='#ff5967' if item['label'] in warned else '#d2e9f5',text='--' if value is None else f'{round(value)}%')
            self.metric_details[index]=item.get('detail','')+(' - unavailable' if value is None else f' - {value:.0f}%')+('' if item['label']=='BAT' else '\nDouble-click: review windows before requesting a normal close')

    def request_cleanup(self,event=None):
        if self._closing:
            return 'break'
        self.hide_tooltip()
        try:
            rows = visible_user_windows()
        except OSError as error:
            messagebox.showwarning('برنامه‌های باز',str(error),parent=self)
            return 'break'
        top=tk.Toplevel(self)
        top.title('برنامه‌های باز | بستن انتخابی')
        top.geometry('490x340')
        tk.Label(top,text='فقط یک پنجره را انتخاب کن. امکان ذخیرهٔ عادی باقی می‌ماند.').pack(padx=10,pady=10)
        values=tk.Listbox(top,exportselection=False)
        values.pack(fill='both',expand=True,padx=12,pady=4)
        for _,_,title,path in rows:
            values.insert('end', f'{title}  [{os.path.basename(path)}]')
        if not rows:
            tk.Label(top,text='پنجرهٔ قابل انتخابی پیدا نشد.').pack()
        def choose():
            indexes=values.curselection()
            if not indexes:return
            if self.demo:
                messagebox.showinfo('حالت نمایش','درخواست بستن شبیه‌سازی شد؛ هیچ برنامه‌ای بسته نشد.',parent=top)
                return
            row=rows[indexes[0]]
            if messagebox.askyesno('بستن عادی',f'برای «{row[2]}» درخواست بستن عادی بفرستم؟',parent=top):
                try:
                    delivered=request_normal_close(row)
                except OSError:
                    delivered=False
                note='درخواست به پنجره فرستاده شد؛ ذخیره را در همان برنامه انجام بده.' if delivered else 'پنجره تغییر کرده یا درخواست پذیرفته نشد.'
                messagebox.showinfo('بستن عادی',note,parent=top)
        tk.Button(top,text='درخواست بستن انتخاب‌شده',command=choose).pack(pady=9)
        return 'break'

    def show_tooltip(self,event,text):
        if self._closing: return
        self.hide_tooltip()
        self.tooltip=tk.Toplevel(self)
        self.tooltip.overrideredirect(True)
        self.tooltip.attributes('-topmost',True)
        self.tooltip.geometry(f'+{event.x_root+10}+{event.y_root+15}')
        tk.Label(self.tooltip,text=text,bg='#213d52',fg='#e2f3ff',font=('Segoe UI',8),padx=7,pady=4).pack()

    def hide_tooltip(self):
        if self.tooltip:
            self.tooltip.destroy()
            self.tooltip=None

    def request_close(self,event=None):
        # Finish Canvas event dispatch before destroying widgets.
        if not self._closing and not self._close_requested:
            self._close_requested=True
            self.after_idle(self.close)
        return 'break'

    def destroy(self):
        if self._closing: return
        self._closing=True
        if self.window_guard:self.window_guard.detach()
        self.withdraw()
        for callback in self.tk.splitlist(self.tk.call('after','info')):
            self.after_cancel(callback)
        self.hide_tooltip()
        self.monitor.close()
        self.finish_destroy()

    def finish_destroy(self):
        if self.monitor.thread.is_alive():
            self.after(25,self.finish_destroy)
            return
        self.monitor.thread.join()
        super().destroy()

    def toggle_period(self):
        self.period.set('PM' if self.period.get() == 'AM' else 'AM')

    def drag_start(self,event):
        self.offset = event.x_root-self.winfo_x(), event.y_root-self.winfo_y()

    def drag_move(self,event):
        self.geometry(f'{event.x_root-self.offset[0]:+d}{event.y_root-self.offset[1]:+d}')

    def sync_timer_mode(self, *args):
        duration = self.timer_mode.get() == 'مدت'
        if duration:
            self.period_button.pack_forget()
            self.hours.set('01')
            self.minutes.set('00')
        else:
            now=datetime.now()+timedelta(minutes=30)
            self.hours.set(now.strftime('%I'))
            self.minutes.set(now.strftime('%M'))
            self.period.set('AM' if now.hour<12 else 'PM')
            self.period_button.pack(side='left',padx=(4,0))
        self.hours_field.high=23 if duration else 12
        self.hours_field.low=0 if duration else 1

    def start(self,action,demo_seconds=None):
        if self.deadline is not None or self.busy:
            return
        now = datetime.now().astimezone()
        mono = time.monotonic()
        precise = self.timer_mode.get() == 'مدت' or demo_seconds is not None
        try:
            if demo_seconds is not None:
                seconds=demo_seconds
            elif precise:
                seconds=duration_seconds(self.hours.get(), self.minutes.get())
            else:
                target=target_today(self.hours.get(), self.minutes.get(), self.period.get(), now)
                seconds=(target-now).total_seconds()
        except (ValueError,TypeError) as error:
            messagebox.showerror('زمان نامعتبر',str(error),parent=self)
            return
        self.action = action
        self.mono_end = mono+seconds if precise else None
        self.deadline = now+timedelta(seconds=seconds)
        self.last_tick = (mono,now.timestamp())
        self.warning_started = None
        self.setup_panel.pack_forget()
        self.running_panel.pack(fill='both',expand=True)
        self.cancel_button.configure(state='normal')
        self.hint.set('نمایشی؛ بدون خاموشی' if self.demo else ('تا خاموشی' if action == 'shutdown' else 'تا خواب'))
        self.show_remaining(math.ceil(seconds))

    def clear_warning(self):
        if self.warning is not None:
            self.warning.destroy()
            self.warning=None
        self.warning_started=None

    def snooze(self):
        self.clear_warning()
        seconds=600
        self.mono_end=time.monotonic()+seconds
        self.deadline=datetime.now().astimezone()+timedelta(seconds=seconds)
        self.last_tick=None

    def show_warning(self,now_mono):
        if self.warning is not None:
            return
        top=self.warning=tk.Toplevel(self)
        top.title('هشدار تایمر پاور')
        top.geometry('360x150')
        top.attributes('-topmost',True)
        top.protocol('WM_DELETE_WINDOW',self.cancel)
        name='خاموشی' if self.action=='shutdown' else 'خواب'
        tk.Label(top,text=f'تا {name}:',font=('Segoe UI',11)).pack(pady=(10,0))
        tk.Label(top,textvariable=self.remaining,font=('Segoe UI',16,'bold')).pack()
        tk.Label(top,text='حالت نمایش: هیچ اقدامی انجام نمی‌شود' if self.demo else 'برای ذخیرهٔ کار، تایمر را لغو یا عقب بینداز.').pack()
        buttons=tk.Frame(top); buttons.pack(pady=6)
        tk.Button(buttons,text='لغو',command=self.cancel).pack(side='left',padx=5)
        tk.Button(buttons,text='۱۰ دقیقه تعویق',command=self.snooze).pack(side='left',padx=5)
        self.warning_started=now_mono

    def show_remaining(self,seconds):
        h, rest = divmod(seconds,3600)
        m, sec = divmod(rest,60)
        self.remaining.set(f'{h:02}:{m:02}:{sec:02}')

    def cancel(self):
        if self.busy:
            return
        self.clear_warning()
        self.deadline = None
        self.mono_end=None
        self.running_panel.pack_forget()
        self.setup_panel.pack(fill='both',expand=True)
        self.hint.set('نمایشی؛ بدون خاموشی' if self.demo else 'مدت یا ساعت مقصد را انتخاب کن')

    def tick(self):
        if self._closing: return
        self.clock_hint.set(datetime.now().astimezone().strftime('%H:%M:%S  %z'))
        if self.result is not None:
            success,detail=self.result
            self.result=None
            self.busy=False
            self.cancel()
            if not success:messagebox.showerror('خطا',detail,parent=self)
        if self.deadline is not None:
            mono=time.monotonic()
            now=datetime.now().astimezone()
            lag = self.last_tick is not None and (mono-self.last_tick[0]>5 or
                   abs((now.timestamp()-self.last_tick[1])-(mono-self.last_tick[0]))>5)
            self.last_tick=(mono,now.timestamp())
            remaining=self.mono_end-mono if self.mono_end is not None else (self.deadline-now).total_seconds()
            if lag and remaining<=60:
                self.cancel()
                self.hint.set('تایمر متوقف شد')
                messagebox.showinfo('تایمر متوقف شد','وقفه یا تغییر ساعت نزدیک موعد تشخیص داده شد. هیچ اقدامی انجام نشد.',parent=self)
            else:
                self.show_remaining(max(0,math.ceil(remaining)))
                lead=8 if self.demo else 60
                if remaining<=lead:
                    self.show_warning(mono)
                if remaining<=0:
                    minimum=2 if self.demo else 10
                    if mono-self.warning_started<minimum:
                        extra=math.ceil(minimum-(mono-self.warning_started))
                        self.mono_end=mono+extra
                        self.deadline=now+timedelta(seconds=extra)
                    else:
                        self.clear_warning()
                        self.deadline=None
                        if self.demo:
                            self.cancel()
                            self.hint.set('نمایش تمام شد')
                            messagebox.showinfo('نتیجهٔ نمایش','زمان تمام شد. ویندوز دست‌نخورده باقی ماند.',parent=self)
                        else:
                            self.busy=True
                            self.cancel_button.configure(state='disabled')
                            self.hint.set('در حال اجرا...')
                            threading.Thread(target=self.execute,args=(self.action,),daemon=True).start()
        self.after(150,self.tick)

    def execute(self, action):
        if self.demo:
            return
        try:
            if action == 'shutdown':
                # /t 0 avoids forced closure of unsaved documents.
                subprocess.run([os.path.join(os.environ['SystemRoot'], 'System32', 'shutdown.exe'), '/s', '/t', '0'], check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                sleep_windows()
            self.result = True, ''
        except Exception as error:
            detail = getattr(error, 'stderr', b'')
            self.result = False, (detail.decode(errors='replace') if isinstance(detail, bytes) and detail else str(error))

    def close(self):
        self._close_requested=False
        if self._closing: return
        if self.busy:
            return
        if self.deadline is not None and not messagebox.askyesno('بستن گجت', 'با بستن گجت تایمر لغو می‌شود. بسته شود؟', parent=self):
            return
        self.destroy()


def release_check():
    """Packaged no-effect regression, returning status to the build script."""
    def need(condition):
        if not condition:
            raise RuntimeError('Release check failed')
    sys.argv.append('--demo')
    app=PowerTimer()
    try:
        app.update()
        guard=app.window_guard
        need(bool(guard and guard.user.IsWindowVisible(guard.hwnd)))
        need(not guard.user.GetWindowLongPtrW(guard.hwnd,-16)&0x00C00000)
        need(bool(guard.user.GetWindowLongPtrW(guard.hwnd,-20)&0x8))
        for mode in (6,0):
            guard.user.ShowWindow(guard.hwnd,mode)
            app.update()
            guard.restore_visibility()
            app.update()
            need(bool(guard.user.IsWindowVisible(guard.hwnd) and not guard.user.IsIconic(guard.hwnd)))
        app.hours.set('01')
        app.minutes.set('00')
        app.start('shutdown')
        need(app.remaining.get()=='01:00:00')
        need(3598<app.mono_end-time.monotonic()<=3600)
        app.snooze()
        need(598<app.mono_end-time.monotonic()<=600)
        app.cancel()
        need(app.deadline is None and app.mono_end is None)
        app.execute('shutdown')
        need(app.result is None)
    finally:
        app.destroy()
        app.mainloop()
    return 0


if __name__ == '__main__':
    if '--release-check' in sys.argv:
        sys.exit(release_check())
    app = PowerTimer()
    if '--smoke-test' in sys.argv:
        def smoke_close():
            box=app.skin.bbox('close')
            x,y=(box[0]+box[2])//2,(box[1]+box[3])//2
            app.skin.event_generate('<Motion>',x=x,y=y)
            app.skin.event_generate('<ButtonPress-1>',x=x,y=y)
        app.after(800, smoke_close)
    app.mainloop()


