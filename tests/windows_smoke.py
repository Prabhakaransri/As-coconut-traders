"""Verify all four Windows launchers using a single disposable app directory."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import time
from xml.etree import ElementTree

from PyInstaller.utils.win32.winmanifest import read_manifest_from_executable


def check_manifest(exe):
    # Check the resource loaded by Windows, including after installation.
    root = ElementTree.fromstring(read_manifest_from_executable(str(exe)))
    settings = root.find('v3:application/v3:windowsSettings',
                         {'v3': 'urn:schemas-microsoft-com:asm.v3'})
    assert settings is not None, 'Windows settings are missing from the EXE'
    legacy = settings.findtext('{http://schemas.microsoft.com/SMI/2005/WindowsSettings}dpiAware')
    modern = settings.findtext('{http://schemas.microsoft.com/SMI/2016/WindowsSettings}dpiAwareness')
    assert legacy == 'true/pm', 'Missing DPI fallback'
    assert modern and modern.split(',')[0].strip() == 'PerMonitorV2', 'Missing PerMonitorV2 manifest'


def check_window_dpi(user32, handle):
    if not hasattr(user32, 'GetWindowDpiAwarenessContext'):
        return  # Windows versions before 10 1607 use the manifest fallback.
    get_context = user32.GetWindowDpiAwarenessContext
    get_context.argtypes = [wintypes.HWND]
    get_context.restype = ctypes.c_void_p
    awareness = user32.GetAwarenessFromDpiAwarenessContext
    awareness.argtypes = [ctypes.c_void_p]
    awareness.restype = ctypes.c_int
    assert awareness(get_context(handle)) == 2, 'Billing window is not per-monitor DPI aware'
    print('PASS per-monitor DPI awareness in the running window')


def windows(child):
    matches = {}
    user32 = ctypes.WinDLL('user32')

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect(handle, param):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        if pid.value == child.pid and user32.IsWindowVisible(handle):
            title = ctypes.create_unicode_buffer(1024)
            user32.GetWindowTextW(handle, title, len(title))
            if title.value:
                matches[title.value] = handle
        return True

    user32.EnumWindows(collect, 0)
    return matches


def smoke():
    stage = Path(__file__).resolve().parents[1]
    app_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else stage / 'dist/AS_Coconut_Traders_Billing'
    separate = ('Sales', 'Stock', 'Owner')
    apps = {role: app_dir / f'ASCT_{role}.exe' for role in separate}
    apps['All-in-One'] = app_dir / 'ASCT_AllInOne.exe'
    for exe in apps.values():
        assert exe.is_file(), exe
        check_manifest(exe)
    for name in ('AS_Coconut_Traders_Logo.png', 'AS_Coconut_Traders_Header_Logo.png', 'Coconut_Banner.png',
                 'fonts/NotoSansTamil-Regular.ttf', 'fonts/NotoSansTamil-Bold.ttf', 'fonts/OFL.txt'):
        assert (app_dir / '_internal' / name).read_bytes() == (stage / name).read_bytes()
    translate = runpy.run_path(str(stage / 'asct_tamil.py'))['translate']
    reminder = '11:30 PM IST closing reminder'
    closing = 'Daily closing reminder'
    user32 = ctypes.WinDLL('user32')
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    with tempfile.TemporaryDirectory(prefix='asct_smoke_') as temporary:
        data = Path(temporary) / 'AS_Coconut_Traders_V72_Fresh_Start'
        data.mkdir()
        db = data / 'billing.db'
        options = {'app_language': 'ta', 'bill_language': 'ta', 'paper': 'A5'}
        (data / 'language_print.json').write_text(json.dumps(options), encoding='utf-8')
        children = {}
        env = dict(os.environ, LOCALAPPDATA=temporary)

        def inspect(role):
            handle = None
            for title, hwnd in windows(children[role]).items():
                if reminder in title or translate(reminder) in title:
                    user32.PostMessageW(hwnd, 0x0111, 1, 0)  # OK
                elif closing in title or translate(closing) in title:
                    user32.PostMessageW(hwnd, 0x0111, 7, 0)  # Exit without sending
                elif f'ASCT {role}' in title and 'V82.4' in title:
                    handle = hwnd
                elif 'Unhandled exception' in title or 'Error' in title or 'பிழை' in title:
                    raise AssertionError(f'{role}: {title}')
            return handle

        def launch_and_close(roles):
            # Allow the first editor to initialise the schema before opening other apps.
            first = roles[0]
            children[first] = subprocess.Popen([str(apps[first])], env=env, cwd=temporary)
            ready_since = None
            for _ in range(480):
                time.sleep(.25)
                handles = {}
                for role, child in children.items():
                    assert child.poll() is None, f'{role} failed during startup ({child.returncode})'
                    handles[role] = inspect(role)
                if len(children) < len(roles) and handles.get(first) and db.is_file():
                    for role in roles[1:]:
                        children[role] = subprocess.Popen([str(apps[role])], env=env, cwd=temporary)
                if len(handles) == len(roles) and all(handles.values()):
                    if ready_since is None:
                        for role, handle in handles.items():
                            check_window_dpi(user32, handle)
                            print(f'PASS {role} running')
                        ready_since = time.monotonic()
                    elif time.monotonic() - ready_since >= 3:
                        break
                else:
                    ready_since = None
            else:
                raise AssertionError(f'Windows not ready for {roles}: {handles}')
            for role in reversed(roles):
                assert user32.PostMessageW(handles[role], 0x0010, 0, 0), role  # WM_CLOSE
            for _ in range(240):
                if all(child.poll() is not None for child in children.values()):
                    break
                for role, child in children.items():
                    if child.poll() is None:
                        inspect(role)
                time.sleep(.25)
            for role, child in children.items():
                assert child.poll() == 0, f'{role} did not exit cleanly ({child.returncode})'
            children.clear()

        try:
            launch_and_close(separate)
            # All-in-One holds both editor locks. Verify that the locks were released
            # on normal exit and that the owner view can run alongside either mode.
            launch_and_close(('All-in-One', 'Owner'))
            assert list(Path(temporary).rglob('billing.db')) == [db], 'Unexpected billing database location'
            con = sqlite3.connect(db)
            try:
                assert con.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
                assert con.execute('SELECT COUNT(*) FROM products').fetchone()[0] == 15
                assert con.execute('SELECT COUNT(*) FROM invoices').fetchone()[0] == 0
                assert con.execute('SELECT COUNT(*) FROM purchases').fetchone()[0] == 0
            finally:
                con.close()
            print('PASS separate apps and All-in-One, one database, Tamil/A5 startup, normal exit and database integrity')
        finally:
            for child in children.values():
                if child.poll() is None:
                    child.terminate()
                    child.wait(10)


if __name__ == '__main__':
    smoke()
