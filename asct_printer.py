"""Print portrait A6/A5 bills without changing Windows printer defaults."""
import ctypes as ct
from itertools import chain
import os


class PrinterUnavailable(RuntimeError):
    """No job was submitted. The caller may open the PDF for manual printing."""


# DMPAPER code, sheet width and height in millimetres.
_PAPER = {'A5': (11, 148, 210), 'A6': (70, 105, 148)}
_DM_COLOR = 0x800
_DMCOLOR_MONOCHROME, _DMCOLOR_COLOR = 1, 2


class _DevMode(ct.Structure):
    """Public prefix of DEVMODEW. The full buffer retains all driver-specific data."""
    _fields_ = [
        ('device', ct.c_uint16 * 32), ('spec', ct.c_uint16), ('driver', ct.c_uint16),
        ('size', ct.c_uint16), ('extra', ct.c_uint16), ('fields', ct.c_uint32),
        ('orientation', ct.c_short), ('paper', ct.c_short), ('length', ct.c_short),
        ('width', ct.c_short), ('scale', ct.c_short), ('copies', ct.c_short),
        ('source', ct.c_short), ('quality', ct.c_short), ('color', ct.c_short),
    ]


_MIN_MODE_SIZE = _DevMode.copies.offset + ct.sizeof(ct.c_short)
_COLOR_MODE_SIZE = _DevMode.color.offset + ct.sizeof(ct.c_short)


class _DocInfo(ct.Structure):
    _fields_ = [('size', ct.c_int), ('name', ct.c_wchar_p), ('output', ct.c_wchar_p),
                ('datatype', ct.c_wchar_p), ('flags', ct.c_uint32)]


def _libraries():
    """Use pointer-sized handles on both 32-bit and 64-bit Windows."""
    spool = ct.WinDLL('winspool.drv', use_last_error=True)
    gdi = ct.WinDLL('gdi32', use_last_error=True)
    handle, text, number = ct.c_void_p, ct.c_wchar_p, ct.c_uint32
    spool.GetDefaultPrinterW.argtypes = [text, ct.POINTER(number)]
    spool.OpenPrinterW.argtypes = [text, ct.POINTER(handle), handle]
    spool.DocumentPropertiesW.argtypes = [handle, handle, text, handle, handle, number]
    spool.ClosePrinter.argtypes = [handle]
    gdi.CreateDCW.argtypes = [text, text, text, handle]
    gdi.CreateDCW.restype = handle
    gdi.GetDeviceCaps.argtypes = [handle, ct.c_int]
    gdi.StartDocW.argtypes = [handle, ct.POINTER(_DocInfo)]
    for name in ('StartPage', 'EndPage', 'EndDoc', 'AbortDoc', 'DeleteDC'):
        getattr(gdi, name).argtypes = [handle]
    return spool, gdi


def _printer_dc(spool, gdi, paper, *, colour=False):
    length = ct.c_uint32()
    spool.GetDefaultPrinterW(None, ct.byref(length))
    if not length.value:
        raise PrinterUnavailable('No default Windows printer.')
    name = ct.create_unicode_buffer(length.value)
    printer = ct.c_void_p()
    if (not spool.GetDefaultPrinterW(name, ct.byref(length)) or
            not spool.OpenPrinterW(name.value, ct.byref(printer), None)):
        raise PrinterUnavailable('Cannot access the default printer.')
    try:
        def properties(out, source, flags):
            return spool.DocumentPropertiesW(None, printer, name.value, out, source, flags)

        size = properties(None, None, 0)
        if size < _MIN_MODE_SIZE:
            raise PrinterUnavailable('Cannot read the printer settings.')
        # Some monochrome drivers expose only the shorter public prefix.
        request = ct.create_string_buffer(max(size, ct.sizeof(_DevMode)))
        result = ct.create_string_buffer(max(size, ct.sizeof(_DevMode)))
        mode = _DevMode.from_buffer(request)
        if properties(request, None, 2) != 1 or not _MIN_MODE_SIZE <= mode.size <= size:
            raise PrinterUnavailable('Cannot read the printer settings.')
        # The driver owns all bytes past dmSize. Only write dmColor if the
        # driver advertises it, and verify the negotiated value before StartDoc.
        supports_mode = bool(mode.fields & _DM_COLOR)
        if colour and not supports_mode:
            raise PrinterUnavailable('Printer does not advertise colour printing.')
        requested = _DMCOLOR_COLOR if colour else _DMCOLOR_MONOCHROME
        if supports_mode:
            if mode.size < _COLOR_MODE_SIZE:
                raise PrinterUnavailable('Cannot read the printer colour setting.')
            mode.color = requested
        # Clear custom paper length, width and form name. Request portrait,
        # a standard sheet, 100% scale and one copy for this job alone.
        mode.fields &= ~(0x4 | 0x8 | 0x10000)
        mode.fields |= 0x1 | 0x2 | 0x10 | 0x100
        mode.orientation, mode.paper = 1, _PAPER[paper][0]
        mode.length = mode.width = 0
        mode.scale, mode.copies = 100, 1
        # DM_IN_BUFFER | DM_OUT_BUFFER. Do not use DM_UPDATE.
        actual = _DevMode.from_buffer(result)
        if (properties(result, request, 10) != 1 or not _MIN_MODE_SIZE <= actual.size <= size
                or actual.paper != mode.paper or actual.orientation != 1):
            raise PrinterUnavailable(f'Printer did not accept portrait {paper}.')
        if supports_mode or actual.fields & _DM_COLOR:
            if (not actual.fields & _DM_COLOR or actual.size < _COLOR_MODE_SIZE
                    or actual.color != requested):
                raise PrinterUnavailable('Printer did not accept the selected colour mode.')
        dc = gdi.CreateDCW('WINSPOOL', name.value, None, result)
        if not dc:
            raise PrinterUnavailable('Cannot open the printer driver.')
        return dc
    finally:
        spool.ClosePrinter(printer)


def _destination(gdi, dc, paper):
    """Verify the actual paper and fit inside the reported printable area."""
    _, width_mm, height_mm = _PAPER[paper]
    # LOGPIXELSX/Y, PHYSICALWIDTH/HEIGHT, HORZRES/VERTRES.
    dx, dy, sheet_w, sheet_h, usable_w, usable_h = (
        gdi.GetDeviceCaps(dc, i) for i in (88, 90, 110, 111, 8, 10))
    if (min(dx, dy, usable_w, usable_h) <= 0 or usable_w > sheet_w or usable_h > sheet_h
            or abs(sheet_w * 25.4 / dx - width_mm) > 2
            or abs(sheet_h * 25.4 / dy - height_mm) > 2):
        raise PrinterUnavailable(f'Cannot confirm {paper} in the printer driver.')
    if not gdi.GetDeviceCaps(dc, 38) & 0x2000:  # RASTERCAPS, RC_STRETCHDIB
        raise PrinterUnavailable('Printer does not support bitmap pages.')
    # The DC origin is already at the printable area's top-left corner. Use
    # physical units here because horizontal and vertical DPI may differ.
    scale = min(usable_w / (dx * width_mm), usable_h / (dy * height_mm))
    w, h = round(dx * width_mm * scale), round(dy * height_mm * scale)
    x, y = (usable_w - w) // 2, (usable_h - h) // 2
    return x, y, x + w, y + h


def _submit(gdi, dc, pages, paper, title, rect, dib):
    """After StartDocW, never trigger an automatic fallback or a second job."""
    info = _DocInfo(ct.sizeof(_DocInfo), str(title), None, None, 0)
    job = gdi.StartDocW(dc, ct.byref(info))
    if job <= 0:
        raise OSError('Windows did not start the print job.')
    try:
        _, width, height = _PAPER[paper]
        for page in pages:
            if abs(page.width / page.height - width / height) > .003:
                raise ValueError(f'Expected a single portrait {paper} page.')
            bitmap = dib(page if page.mode == 'RGB' else page.convert('RGB'))
            if gdi.StartPage(dc) <= 0:
                raise OSError('Unable to begin a page.')
            bitmap.draw(dc, rect)
            if gdi.EndPage(dc) <= 0:
                raise OSError('Unable to finish a page.')
        if gdi.EndDoc(dc) <= 0:
            raise OSError('Unable to finish the print job.')
        return job
    except Exception as exc:
        gdi.AbortDoc(dc)
        raise OSError(f'Check printer job {job} before reprinting. {exc}') from exc


def print_pages(pages, paper, title, *, colour=False):
    """Submit one job containing all the supplied full-page PIL images."""
    if paper not in _PAPER:
        raise ValueError('Choose A6 or A5 paper.')
    if os.name != 'nt':
        raise PrinterUnavailable('Direct printing requires Windows.')
    try:
        from PIL.ImageWin import Dib
        spool, gdi = _libraries()
        dc = _printer_dc(spool, gdi, paper, colour=colour)
    except (OSError, ImportError, AttributeError) as exc:
        raise PrinterUnavailable('Windows printing is unavailable.') from exc
    try:
        rect = _destination(gdi, dc, paper)
        iterator = iter(pages)
        first = next(iterator, None)
        if first is None:
            raise ValueError('The bill has no pages.')
        return _submit(gdi, dc, chain((first,), iterator), paper, title, rect, Dib)
    finally:
        gdi.DeleteDC(dc)
