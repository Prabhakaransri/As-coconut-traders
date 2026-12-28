"""Start and close only our child EXE, checking its disposable database."""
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
    exe = app_dir / 'AS_Coconut_Traders_Billing.exe'
    assert exe.is_file()
    check_manifest(exe)
    for name in ('AS_Coconut_Traders_Logo.png', 'AS_Coconut_Traders_Header_Logo.png', 'Coconut_Banner.png',
                 'fonts/NotoSansTamil-Regular.ttf', 'fonts/NotoSansTamil-Bold.ttf', 'fonts/OFL.txt'):
        assert (exe.parent / '_internal' / name).read_bytes() == (stage / name).read_bytes()
    translate = runpy.run_path(str(stage / 'asct_tamil.py'))['translate']
    reminder = '11:30 PM IST closing reminder'
    closing = 'Daily closing reminder'
    user32 = ctypes.WinDLL('user32')
    with tempfile.TemporaryDirectory(prefix='asct_smoke_') as temporary:
        data = Path(temporary) / 'AS_Coconut_Traders_V72_Fresh_Start'
        data.mkdir()
        options = {'app_language': 'ta', 'bill_language': 'ta', 'paper': 'A5'}
        (data / 'language_print.json').write_text(json.dumps(options), encoding='utf-8')
        child = subprocess.Popen([str(exe)], env=dict(os.environ, LOCALAPPDATA=temporary), cwd=temporary)
        seen = False
        try:
            for _ in range(360):
                time.sleep(.25)
                if child.poll() is not None:
                    break
                for title, handle in windows(child).items():
                    if reminder in title or translate(reminder) in title:
                        user32.PostMessageW(handle, 0x0111, 1, 0)  # OK
                    elif closing in title or translate(closing) in title:
                        user32.PostMessageW(handle, 0x0111, 7, 0)  # Exit without sending
                    elif 'Premium Billing V82.2' in title and not seen:
                        check_window_dpi(user32, handle)
                        seen = True
                        time.sleep(3)
                        user32.PostMessageW(handle, 0x0010, 0, 0)  # WM_CLOSE
                    elif 'Unhandled exception' in title or 'Error' in title:
                        raise AssertionError(title)
            assert child.poll() == 0 and seen, 'EXE did not start and exit cleanly'
            db = data / 'billing.db'
            assert db.is_file(), 'Temporary database missing'
            con = sqlite3.connect(db)
            try:
                assert con.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
                assert con.execute('SELECT COUNT(*) FROM products').fetchone()[0] == 15
            finally:
                con.close()
            print('PASS packaged artwork, Tamil fonts, Tamil/A5 startup, normal exit and database integrity')
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(10)


if __name__ == '__main__':
    smoke()
