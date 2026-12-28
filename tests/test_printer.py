"""Mock the Windows driver, so these checks never reach a physical printer."""
import ctypes as ct
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import asct_printer as printer


class PrinterTest(unittest.TestCase):
    def setUp(self):
        self.gdi = Mock()
        self.gdi.CreateDCW.return_value = 12345678900
        self.gdi.StartDocW.return_value = 20
        self.gdi.StartPage.return_value = 1
        self.gdi.EndPage.return_value = 1
        self.gdi.EndDoc.return_value = 1
        self.settings = {88: 300, 90: 600, 110: 1240, 111: 3496, 8: 1170, 10: 3320, 38: 0x2000}
        self.gdi.GetDeviceCaps.side_effect = lambda dc, code: self.settings[code]
        self.spool = Mock()
        self.spool.GetDefaultPrinterW.side_effect = self.default_printer
        self.spool.DocumentPropertiesW.side_effect = self.properties
        self.page = SimpleNamespace(mode='RGB', width=1191, height=1678)

    def default_printer(self, data, length):
        ct.cast(length, ct.POINTER(ct.c_uint32)).contents.value = 5
        if data is None:
            return 0
        data.value = 'Mock'
        return 1

    def properties(self, hwnd, handle, name, out, source, flags):
        if flags == 0:
            return 240
        if flags == 2:
            mode = printer._DevMode.from_buffer(out)
            mode.size, mode.extra = 220, 20
            mode.fields = 0x1000C
            mode.orientation, mode.paper, mode.copies = 2, 9, 3
            out[225] = b'X'
            return 1
        self.assertEqual(flags, 10)
        self.assertEqual(source[225], b'X')
        mode = printer._DevMode.from_buffer(source)
        self.assertEqual((mode.orientation, mode.paper, mode.copies), (1, 70, 1))
        self.assertEqual(mode.fields & 0x1000C, 0)
        out[:] = source[:]
        return 1

    def test_portrait_job_uses_private_settings_and_one_document(self):
        self.assertEqual(printer._DevMode.paper.offset, 78)
        self.assertEqual(printer._DevMode.copies.offset, 86)
        dc = printer._printer_dc(self.spool, self.gdi, 'A6')
        self.spool.ClosePrinter.assert_called_once()
        rect = printer._destination(self.gdi, dc, 'A6')
        self.assertEqual(rect, (0, 11, 1170, 3309))
        dib = Mock()
        job = printer._submit(self.gdi, dc, [self.page, self.page], 'A6', 'Test', rect, dib)
        self.assertEqual(job, 20)
        self.gdi.StartDocW.assert_called_once()
        self.assertEqual(dib.return_value.draw.call_count, 2)
        self.gdi.EndDoc.assert_called_once_with(dc)
        self.gdi.AbortDoc.assert_not_called()

    def test_rejected_size_never_submits(self):
        self.settings.update({110: 1748, 111: 4961})
        printer._destination(self.gdi, 1, 'A5')
        with patch.object(printer, 'os', SimpleNamespace(name='nt')), \
             patch.object(printer, '_libraries', return_value=(self.spool, self.gdi)):
            with self.assertRaises(printer.PrinterUnavailable):
                printer.print_pages([self.page], 'A6', 'Test')
        self.gdi.StartDocW.assert_not_called()
        self.gdi.DeleteDC.assert_called_once()

    def test_job_error_aborts_without_retry(self):
        self.gdi.EndPage.return_value = 0
        with self.assertRaisesRegex(OSError, 'job 20'):
            printer._submit(self.gdi, 1, [self.page], 'A6', 'Test', (0, 0, 100, 100), Mock())
        self.gdi.StartDocW.assert_called_once()
        self.gdi.AbortDoc.assert_called_once_with(1)
        self.gdi.EndDoc.assert_not_called()

    def test_invalid_paper_rejected(self):
        with self.assertRaises(ValueError):
            printer.print_pages([], 'A4', 'Test')


if __name__ == '__main__':
    unittest.main()
