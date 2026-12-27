"""Start and close only our child EXE, checking its disposable database."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import sys
import time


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
    for name in ('AS_Coconut_Traders_Logo.png', 'AS_Coconut_Traders_Header_Logo.png', 'Coconut_Banner.png'):
        assert (exe.parent / '_internal' / name).read_bytes() == (stage / name).read_bytes()
    user32 = ctypes.WinDLL('user32')
    with tempfile.TemporaryDirectory(prefix='asct_smoke_') as temporary:
        child = subprocess.Popen([str(exe)], env=dict(os.environ, LOCALAPPDATA=temporary), cwd=temporary)
        seen = False
        try:
            for _ in range(360):
                time.sleep(.25)
                if child.poll() is not None:
                    break
                for title, handle in windows(child).items():
                    if '11:30 PM IST closing reminder' in title:
                        user32.PostMessageW(handle, 0x0111, 1, 0)  # OK
                    elif 'Daily closing reminder' in title:
                        user32.PostMessageW(handle, 0x0111, 7, 0)  # Exit without sending
                    elif 'Premium Billing V82' in title and not seen:
                        seen = True
                        time.sleep(3)
                        user32.PostMessageW(handle, 0x0010, 0, 0)  # WM_CLOSE
                    elif 'Unhandled exception' in title or 'Error' in title:
                        raise AssertionError(title)
            assert child.poll() == 0 and seen, 'EXE did not start and exit cleanly'
            db = Path(temporary) / 'AS_Coconut_Traders_V72_Fresh_Start/billing.db'
            assert db.is_file(), 'Temporary database missing'
            con = sqlite3.connect(db)
            try:
                assert con.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
                assert con.execute('SELECT COUNT(*) FROM products').fetchone()[0] == 15
            finally:
                con.close()
            print('PASS packaged artwork, EXE startup, normal exit and database integrity')
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(10)


if __name__ == '__main__':
    smoke()
