"""An operator can change application layouts without restarting the computer."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from asct_roles import EditorLocks, launch_role


class LayoutTests(unittest.TestCase):
    def test_launch_targets(self):
        with patch.object(sys, 'frozen', True, create=True):
            for name, expected in [('ASCT_AllInOne.exe','all'), ('ASCT_Sales.exe','sales'),
                                   ('ASCT_Stock.exe','stock')]:
                with patch.object(sys, 'executable', name):
                    self.assertEqual(launch_role('__main__'),expected)
        with patch.object(sys, 'argv', ['billing.py','--all']), patch.dict('os.environ', ASCT_ROLE=''):
            self.assertEqual(launch_role('__main__'),'all')

    def test_switch_both_ways_and_release_partial_locks(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            sales, stock, combined, other = [EditorLocks(data, role) for role in ('sales','stock','all','all')]
            try:
                self.assertTrue(stock.acquire())
                self.assertFalse(combined.acquire())
                self.assertTrue(sales.acquire())
                stock.release()
                self.assertFalse(combined.acquire())
                sales.release()
                self.assertTrue(combined.acquire())
                for editor in (sales,stock,other):
                    self.assertFalse(editor.acquire())
                combined.release()
                self.assertTrue(sales.acquire())
                self.assertTrue(stock.acquire())
            finally:
                for editor in (sales,stock,combined,other):
                    editor.release()
