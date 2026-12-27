"""Exercise the real Tk app and bundled artwork against disposable databases."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parent
APP = BASE / 'AS_Coconut_Traders_Billing.py'
SAMPLES = BASE / 'tests/sample_workflow.py'


def run_suite(directory, suite):
    assert directory and os.environ.get('LOCALAPPDATA') == directory
    assert not any(Path(directory).iterdir()), 'Test directory must be empty'
    import tkinter.messagebox as dialogs
    def unexpected(*args, **kwargs):
        raise AssertionError(f'Unexpected startup dialog {args}')
    dialogs.showerror = dialogs.showwarning = dialogs.showinfo = unexpected
    context = {'__file__': str(APP), '__name__': 'test_app'}
    def execute(path):
        exec(compile(path.read_bytes(), str(path), 'exec'), context)
    execute(APP)
    try:
        assert context['DB'].is_relative_to(directory)
        execute(SAMPLES)
        if suite != SAMPLES:
            execute(suite)
        results = context['results']
        for name, status, err in results:
            print('TEST', name, status, err, flush=True)
        failed = sum(status != 'PASS' for _, status, _ in results)
        print(suite.name, 'TOTAL', len(results), 'FAILED', failed, flush=True)
        if failed:
            raise SystemExit(1)
    finally:
        try:
            context['root'].destroy()
        except context['tk'].TclError:
            pass
        context['con'].close()


def main():
    if len(sys.argv) == 4 and sys.argv[1] == '--isolated':
        run_suite(sys.argv[2], Path(sys.argv[3]))
        return
    suites = sorted((BASE / 'tests').glob('*_workflow.py'))
    if sys.argv[1:]:
        suites = [s for s in suites if s.stem in sys.argv[1:]]
        if not suites:
            raise SystemExit('No matching workflow')
    elif len(suites) > 1:
        suites.remove(SAMPLES)  # Each suite starts with a fresh sample workflow.
    failed = False
    for suite in suites:
        with tempfile.TemporaryDirectory(prefix='asct_tests_') as directory:
            env = dict(os.environ, LOCALAPPDATA=directory, PYTHONUTF8='1')
            cmd = [sys.executable, str(Path(__file__).resolve()), '--isolated', directory, str(suite)]
            if os.name != 'nt' and not env.get('DISPLAY'):
                cmd = ['xvfb-run', '-a', '-s', '-screen 0 1440x900x24', *cmd]
            failed |= subprocess.run(cmd, env=env, timeout=120).returncode != 0
    raise SystemExit(int(failed))


if __name__ == '__main__':
    main()
