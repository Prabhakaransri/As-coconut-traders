"""Review a draft using the receipt renderer, without a file or a print job."""
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

from asct_ui import BLUE, DARK, EDGE, GREEN, INK, MUTED, WHITE, icon


class BillPreview(tk.Toplevel):
    """Read-only snapshot. Keep only the current page's bitmap at print resolution."""
    zoom_steps = (1, 1.25, 1.5, 1.75, 2, 2.5, 3)

    def __init__(self, parent, ui, render, paid, set_colour):
        self.render = render
        self.set_colour = set_colour
        bill = render(not ui.locale.options.print_colour)
        first = next(bill.images())
        super().__init__(parent)
        self.withdraw()
        self.ui, self.bill, self.source = ui, bill, first
        self.page = self.zoom_index = 0
        self.redraw = None
        self.title(ui.locale.text('Print preview') + '  ·  ' + bill.paper)
        self.transient(parent)
        px = ui.px
        w = min(px(932), self.winfo_screenwidth()-32)
        h = min(px(844), self.winfo_screenheight()-94)
        self.minsize(min(w, px(730)), min(h, px(460)))
        x = parent.winfo_rootx() + (parent.winfo_width()-w)//2
        y = parent.winfo_rooty() + (parent.winfo_height()-h)//2
        self.geometry(f'{w}x{h}+{max(0, x)}+{max(0, y)}')
        self.configure(bg=WHITE)
        self._summary(paid, h < px(470))

        viewer = tk.Frame(self, bg=DARK)
        viewer.pack(fill='both', expand=True)
        self._toolbar(viewer)
        body = tk.Frame(viewer, bg='#E3EAF3')
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.canvas = c = tk.Canvas(body, highlightthickness=0, bg=body['bg'])
        c.grid(row=0, column=0, sticky='nsew')
        self.vertical = ttk.Scrollbar(body, orient='vertical', command=c.yview)
        self.horizontal = ttk.Scrollbar(body, orient='horizontal', command=c.xview)
        c.configure(yscrollcommand=self.vertical.set, xscrollcommand=self.horizontal.set)
        c.bind('<Configure>', self._resized)
        c.bind('<Button-1>', lambda e: c.scan_mark(e.x, e.y))
        c.bind('<B1-Motion>', lambda e: c.scan_dragto(e.x, e.y, gain=1))
        for key in ('MouseWheel', 'Button-4', 'Button-5'):
            self.bind('<'+key+'>', self._wheel)
        for key, delta in (('Prior', -1), ('Left', -1), ('Next', 1), ('Right', 1)):
            self.bind('<'+key+'>', lambda e, step=delta: self.change_page(step))
        for key, delta in (('plus', 1), ('equal', 1), ('minus', -1), ('0', 0)):
            self.bind('<'+key+'>', lambda e, step=delta: self.zoom_by(step))
        self.bind('<Escape>', lambda e: self.destroy())
        ui.locale.walk(self)
        self.deiconify()
        self.update_idletasks()
        self.grab_set()
        self.focus_set()

    def _summary(self, paid, compact):
        ui, bill = self.ui, self.bill
        px = ui.px
        side = tk.Frame(self, bg=WHITE, width=px(280), padx=px(20), pady=px(8 if compact else 16))
        side.pack(side='right', fill='y')
        side.pack_propagate(False)
        heading = tk.Frame(side, bg=WHITE)
        heading.pack(fill='x')
        tk.Label(heading, image=icon('print', BLUE, px(32), '#E8F0FF', px(6)),
                 bg=WHITE).pack(side='left', padx=(0, px(8)))
        title_size = 16 if ui.locale.options.app_language == 'ta' else 19
        tk.Label(heading, text='Print preview', font=ui.font(title_size, 'bold'), fg=INK,
                 bg=WHITE).pack(side='left')
        language = 'தமிழ்' if bill.ta else 'English'
        tk.Label(side, text=f'{bill.paper}   ·   {language}', font=ui.font(15, 'bold'),
                 fg=MUTED, bg=WHITE).pack(anchor='w', pady=px(4 if compact else 10))
        self.monochrome = tk.BooleanVar(self, value=not ui.locale.options.print_colour)
        ttk.Style(self).configure('Preview.TCheckbutton', background=WHITE, foreground=INK,
                                  font=ui.font(14))
        self.print_mode = ttk.Checkbutton(side, style='Preview.TCheckbutton', text='Black & white',
                                         variable=self.monochrome, command=self._toggle_mode)
        self.print_mode.pack(anchor='w', pady=(0, px(4 if compact else 10)))
        tk.Frame(side, height=1, bg=EDGE).pack(fill='x')
        self.back = ttk.Button(side, text='Back to edit', command=self.destroy)
        self.back.pack(side='bottom', fill='x')
        tk.Label(side, text='Not yet saved', fg='#8D4707', bg='#FFF3DB',
                 font=ui.font(14, 'bold'), pady=px(6)).pack(side='bottom', fill='x', pady=px(12))

        balance, amount = bill.data['amounts'][-1]
        colour = GREEN if not amount or balance == 'Available advance' else '#A34B08'
        for key, value, fg in (('Bill total', bill.data['total'], INK),
                               ('Paid now', paid, INK), (balance, amount, colour)):
            tk.Label(side, text=key, font=ui.font(14), fg=MUTED,
                     bg=WHITE).pack(anchor='w', pady=(px(4 if compact else 14), px(2)))
            text = f'₹{value:,.2f}'
            face = ui.fit(text, px(228), 19 if compact else 24, 12)
            tk.Label(side, text=text, font=face, fg=fg, bg=WHITE).pack(anchor='w')

    def _toolbar(self, viewer):
        ui, px = self.ui, self.ui.px
        bar = tk.Frame(viewer, bg=DARK, padx=px(12), pady=px(10))
        bar.pack(fill='x')

        def button(glyph, action):
            widget = ttk.Button(bar, image=icon(glyph, INK, px(16)), style='Soft.TButton',
                                command=action, width=0, cursor='hand2')
            widget.pack(side='left')
            return widget

        self.previous = button('collapse', lambda: self.change_page(-1))
        self.counter = tk.Label(bar, bg=DARK, fg=WHITE, font=ui.font(14, 'bold'))
        self.counter.pack(side='left', padx=px(9))
        self.following = button('expand', lambda: self.change_page(1))
        self._page_status()
        tk.Frame(bar, bg=DARK).pack(side='left', fill='x', expand=True)
        self.smaller = button('minus', lambda: self.zoom_by(-1))
        self.percent = tk.Label(bar, bg=DARK, fg=WHITE, font=ui.font(14, 'bold'), width=5)
        self.percent.pack(side='left', padx=px(3))
        self.larger = button('plus', lambda: self.zoom_by(1))
        ttk.Button(bar, text='Fit page', style='Soft.TButton', width=0,
                   command=lambda: self.zoom_by(0)).pack(side='left', padx=(px(10), 0))
        self._zoom_status()

    def _page_status(self):
        count = len(self.bill.pages)
        self.counter.configure(text=f'{self.page+1} / {count}')
        self.previous.state(['!disabled' if self.page else 'disabled'])
        self.following.state(['!disabled' if self.page+1 < count else 'disabled'])

    def _toggle_mode(self):
        if not self.set_colour(not self.monochrome.get()):
            self.monochrome.set(not self.ui.locale.options.print_colour)
            return
        self.bill = self.render(self.monochrome.get())
        self.change_page(0)

    def _zoom_status(self):
        self.percent.configure(text=f'{self.zoom_steps[self.zoom_index]:.0%}')
        self.smaller.state(['!disabled' if self.zoom_index else 'disabled'])
        self.larger.state(['!disabled' if self.zoom_index+1 < len(self.zoom_steps) else 'disabled'])

    def change_page(self, step):
        index = self.page + step
        if 0 <= index < len(self.bill.pages):
            # Render on demand in either direction, without walking earlier pages.
            self.source = self.bill._draw(self.bill.pages[index])
            self.page = index
            self._page_status()
            self._draw()

    def zoom_by(self, step):
        self.zoom_index = max(0, min(self.zoom_index+step, len(self.zoom_steps)-1)) if step else 0
        self._zoom_status()
        self._draw()

    def _wheel(self, event):
        direction = 1 if event.num == 4 or event.delta > 0 else -1
        if event.state & 4:
            self.zoom_by(direction)
        elif self.zoom_index:
            self.canvas.yview_scroll(-direction, 'units')
        else:
            self.change_page(-direction)
        return 'break'

    def _resized(self, event):
        if self.redraw:
            self.after_cancel(self.redraw)
        self.redraw = self.after_idle(self._draw)

    def _draw(self):
        self.redraw = None
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        pad = self.ui.px(16)
        if min(w, h) <= pad*2:
            return
        if self.zoom_index:
            self.vertical.grid(row=0, column=1, sticky='ns')
            self.horizontal.grid(row=1, column=0, sticky='ew')
        else:
            self.vertical.grid_remove()
            self.horizontal.grid_remove()
        c.configure(cursor='fleur' if self.zoom_index else '')
        fit = min((w-2*pad)/self.source.width, (h-2*pad)/self.source.height)
        scale = fit * self.zoom_steps[self.zoom_index]
        width, height = round(self.source.width*scale), round(self.source.height*scale)
        x, y = max(pad, (w-width)//2), max(pad, (h-height)//2)
        image = self.source.resize((width, height), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(image, master=self)
        c.delete('all')
        c.create_rectangle(x+2, y+3, x+width+2, y+height+3, fill='#BDCADB', outline='')
        c.create_image(x, y, image=self.photo, anchor='nw')
        c.configure(scrollregion=(0, 0, width+2*x, height+2*y))
        c.xview_moveto(0)
        c.yview_moveto(0)

    def destroy(self):
        if self.redraw:
            self.after_cancel(self.redraw)
        super().destroy()
