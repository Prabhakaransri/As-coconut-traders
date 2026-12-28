"""Render Tk text at the display's native pixel density, including when moving monitors."""
import os
from tkinter import font as tkfont


def enable_native_dpi():
    """Request the same mode as the EXE manifest for python.exe launches."""
    if os.name != 'nt':
        return
    import ctypes
    try:
        user = ctypes.WinDLL('user32', use_last_error=True)
        if user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
        if ctypes.get_last_error() == 5:  # manifest already set the process mode
            return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()


class Display:
    """Named fonts keep existing widgets and unsaved inputs alive during a resize."""
    ZOOMS = (90, 100, 110, 120, 130, 140)

    def __init__(self, root, data):
        self.root = root
        self.path = data / 'display_zoom.txt'
        self.zoom = 100
        try:
            value = int(self.path.read_text(encoding='ascii'))
            if value in self.ZOOMS:
                self.zoom = value
        except (ValueError, OSError):
            pass
        self._dpi_reader = None
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            try:
                self._dpi_reader = ctypes.windll.user32.GetDpiForWindow
                self._dpi_reader.argtypes = (wintypes.HWND,)
                self._dpi_reader.restype = wintypes.UINT
            except (AttributeError, OSError):
                pass
        self.dpi = self.read_dpi()
        self.scale = self.dpi / 96 * self.zoom / 100
        families = set(tkfont.families(root))
        self.family = next((name for name in ('Segoe UI', 'Open Sans', 'Noto Sans', 'DejaVu Sans', 'helvetica')
                            if name in families), 'TkDefaultFont')
        self._fonts = {}
        self._listeners = []
        self._pending = None
        self._apply()
        root.option_add('*Font', self.font(15))
        root.option_add('*TCombobox*Listbox.font', self.font(15))
        for key, step in (('plus', 1), ('equal', 1), ('KP_Add', 1), ('minus', -1), ('KP_Subtract', -1), ('0', 0)):
            root.bind('<Control-'+key+'>', lambda event, n=step: self.step(n), add='+')
        if self._dpi_reader:
            root.bind('<Configure>', self._moved, add='+')
            root.bind('<Map>', self._moved, add='+')

    def read_dpi(self):
        if self._dpi_reader:
            dpi = self._dpi_reader(self.root.winfo_id())
            if dpi:
                return dpi
        return max(96, round(self.root.winfo_fpixels('1i')))

    def _moved(self, event):
        if event.widget is self.root and not self._pending:
            self._pending = self.root.after(90, self._check_monitor)

    def _check_monitor(self):
        self._pending = None
        dpi = self.read_dpi()
        if dpi != self.dpi:
            self.dpi = dpi
            self._apply()

    def px(self, value):
        return round(value * self.scale)

    def font(self, size, weight='normal'):
        key = size, weight
        if key not in self._fonts:
            self._fonts[key] = tkfont.Font(root=self.root, family=self.family, size=-self.px(size), weight=weight)
        return self._fonts[key]

    def fit(self, text, width, size, minimum=12, weight='bold'):
        for n in range(size, minimum, -1):
            if self.font(n, weight).measure(text) <= width:
                return self.font(n, weight)
        return self.font(minimum, weight)

    def listen(self, setup):
        self._listeners.append(setup)
        setup()

    def _apply(self):
        self.scale = self.dpi / 96 * self.zoom / 100
        for (size, _), font in self._fonts.items():
            font.configure(size=-self.px(size))
        for name in ('TkDefaultFont', 'TkTextFont', 'TkMenuFont', 'TkHeadingFont'):
            tkfont.nametofont(name, root=self.root).configure(family=self.family, size=-self.px(15))
        for update in self._listeners:
            update()

    def step(self, direction):
        value = self.zoom + 10 * direction if direction else 100
        if value in self.ZOOMS and value != self.zoom:
            self.zoom = value
            self._apply()
            try:
                self.path.write_text(str(value), encoding='ascii')
            except OSError:
                pass  # read-only preferences still allow resizing for this session
        return 'break'

    def scale_tables(self, pages):
        """Legacy layouts specify widths in pixels at 96 dpi, independent of fonts."""
        from tkinter import ttk
        def collect(widget):
            if isinstance(widget, ttk.Treeview):
                yield widget, [(col, widget.column(col, 'width')) for col in widget['columns']]
            for child in widget.winfo_children():
                yield from collect(child)
        tables = [t for page in pages for t in collect(page)]
        def resize():
            for tree, columns in tables:
                for col, width in columns:
                    tree.column(col, width=self.px(width))
        self.listen(resize)
