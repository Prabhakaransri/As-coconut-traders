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
        self.default_color = None
        self.mode_size = 220
        self.negotiate = None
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
            mode.size, mode.extra = self.mode_size, 240 - self.mode_size
            mode.fields = 0x1000C
            mode.orientation, mode.paper, mode.copies = 2, 9, 3
            if self.default_color is not None:
                mode.fields |= 0x800
                mode.color = self.default_color
            elif mode.size == 88:
                out[88:96] = b'PRIVATE!'
            out[225] = b'X'
            return 1
        self.assertEqual(flags, 10)
        self.assertEqual(source[225], b'X')
        mode = printer._DevMode.from_buffer(source)
        self.assertEqual((mode.orientation, mode.paper, mode.copies), (1, 70, 1))
        self.assertEqual(mode.fields & 0x1000C, 0)
        out[:] = source[:]
        if self.negotiate:
            self.negotiate(printer._DevMode.from_buffer(out))
        return 1

    def print_job(self, **options):
        with patch.object(printer, 'os', SimpleNamespace(name='nt')), \
             patch.object(printer, '_libraries', return_value=(self.spool, self.gdi)), \
             patch('PIL.ImageWin.Dib') as dib:
            job = printer.print_pages([self.page], 'A6', 'Test', **options)
            dib.assert_called_once_with(self.page)
            return job

    def test_per_job_colour_and_monochrome_override_opposite_defaults(self):
        self.assertEqual(printer._DevMode.color.offset, 92)
        for default, expected, options in [(1, 2, {'colour': True}), (2, 1, {})]:
            with self.subTest(default=default):
                self.default_color = default
                self.assertEqual(self.print_job(**options), 20)
                settings = self.gdi.CreateDCW.call_args.args[3]
                actual = printer._DevMode.from_buffer(settings)
                self.assertEqual(actual.fields & 0x800, 0x800)
                self.assertEqual(actual.color, expected)
                self.assertEqual([c.args[-1] for c in self.spool.DocumentPropertiesW.call_args_list],
                                 [0, 2, 10])  # No DM_UPDATE.
                self.spool.DocumentPropertiesW.reset_mock()
        self.assertEqual(self.gdi.StartDocW.call_count, 2)

    def test_mono_driver_still_prints_black_and_white_without_touching_private_data(self):
        self.mode_size = 88
        self.assertEqual(self.print_job(), 20)
        settings = self.gdi.CreateDCW.call_args.args[3]
        self.assertEqual(settings[88:96], b'PRIVATE!')
        self.assertFalse(printer._DevMode.from_buffer(settings).fields & 0x800)

    def test_unsupported_colour_falls_back_before_any_job(self):
        with self.assertRaises(printer.PrinterUnavailable):
            self.print_job(colour=True)
        self.spool.ClosePrinter.assert_called_once()
        self.gdi.CreateDCW.assert_not_called()
        self.gdi.StartDocW.assert_not_called()

    def test_ignored_reversed_or_truncated_colour_field_never_submits(self):
        self.default_color = 1
        for colour, change in [
                (True, lambda mode: setattr(mode, 'fields', mode.fields & ~0x800)),
                (True, lambda mode: setattr(mode, 'color', 1)),
                (False, lambda mode: setattr(mode, 'color', 2)),
                (True, lambda mode: setattr(mode, 'size', 92))]:
            self.negotiate = change
            with self.assertRaises(printer.PrinterUnavailable):
                self.print_job(colour=colour)
        self.assertEqual(self.spool.ClosePrinter.call_count, 4)
        self.gdi.CreateDCW.assert_not_called()
        self.gdi.StartDocW.assert_not_called()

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
