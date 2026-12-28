"""Day selection shared by sales entry and the read-only owner dashboard."""
import calendar
from datetime import date, timedelta
import tkinter as tk
from tkinter import ttk

from asct_ui import Action, BLUE, INK, MUTED, WHITE

_MONTHS_TA = ('ஜனவரி', 'பிப்ரவரி', 'மார்ச்', 'ஏப்ரல்', 'மே', 'ஜூன்',
              'ஜூலை', 'ஆகஸ்ட்', 'செப்டம்பர்', 'அக்டோபர்', 'நவம்பர்', 'டிசம்பர்')
_DAYS_TA = ('தி', 'செ', 'பு', 'வி', 'வெ', 'ச', 'ஞா')


def parse_bill_date(value):
    """Require the exact sortable date format used by the reports and stock ledger."""
    try:
        day = date.fromisoformat(value)
        if day.isoformat() != value:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError('Enter date in YYYY-MM-DD format.') from None
    if day > date.today():
        raise ValueError('Choose today or an earlier bill date.')
    return day


def pick_date(parent, ui, variable, title='Choose date'):
    """Set the caller's ISO date only after a day is chosen."""
    px, locale = ui.px, ui.locale
    tamil = locale.options.app_language == 'ta'
    today = date.today()
    try:
        chosen = parse_bill_date(variable.get())
    except ValueError:
        chosen = today
    window = tk.Toplevel(parent)
    window.transient(parent.winfo_toplevel())
    window.title(locale.text(title))
    window.resizable(False, False)
    window.configure(bg=WHITE, padx=px(14), pady=px(12))
    first = chosen.replace(day=1)

    def choose(day):
        window.destroy()
        variable.set(day.isoformat())

    def caption(widget, label, size, color):
        if tamil:
            widget.art = locale.photo(label, px(size), True, color)
            widget.configure(image=widget.art)
        else:
            widget.configure(text=label, font=ui.font(size, 'bold'), fg=color)

    def button(parent, command, label='', bg='#EAF1FF', fg=BLUE):
        return tk.Button(parent, command=command, bg=bg, fg=fg, text=label,
                         activebackground='#D3E3FF', activeforeground=INK,
                         disabledforeground='#99A9BD', font=ui.font(15, 'bold'),
                         relief='flat', bd=0, cursor='hand2', highlightthickness=1,
                         highlightbackground=bg, highlightcolor=BLUE,
                         padx=0, pady=0)

    def change_month(step):
        nonlocal first
        year, month = divmod(first.year * 12 + first.month - 1 + step, 12)
        if year >= 1 and (year, month + 1) <= (today.year, today.month):
            first = date(year, month + 1, 1)
            render()

    previous = button(window, lambda: change_month(-1), '‹')
    previous.grid(row=0, column=0, sticky='nsew')
    heading = tk.Label(window, bg=WHITE)
    heading.grid(row=0, column=1, columnspan=5)
    following = button(window, lambda: change_month(1), '›')
    following.grid(row=0, column=6, sticky='nsew')
    for col, label in enumerate(_DAYS_TA if tamil else calendar.day_abbr):
        window.columnconfigure(col, minsize=px(44), uniform='days')
        day_label = tk.Label(window, bg=WHITE)
        caption(day_label, label, 13, MUTED)
        day_label.grid(row=1, column=col, pady=(px(8), px(3)))
    for row in (0, 2, 3, 4, 5, 6, 7, 8):
        window.rowconfigure(row, minsize=px(37))
    shortcuts = tk.Frame(window, bg=WHITE)
    shortcuts.grid(row=8, column=0, columnspan=7, sticky='nsew', pady=(px(8), 0))
    for label, offset in [('Yesterday', 1), ('Today', 0)]:
        key = button(shortcuts, lambda n=offset: choose(date.today() - timedelta(days=n)))
        caption(key, locale.text(label), 14, BLUE)
        key.pack(side='left', expand=True, fill='both', padx=px(2), ipady=px(5))

    def render():
        month = (_MONTHS_TA[first.month - 1] if tamil else calendar.month_name[first.month])
        caption(heading, f'{month} {first.year}', 17, INK)
        previous.configure(state='disabled' if first == date.min else 'normal')
        following.configure(state='disabled' if first == today.replace(day=1) else 'normal')
        for row in range(2, 8):
            for widget in window.grid_slaves(row=row):
                widget.destroy()
        for n in range(1, calendar.monthrange(first.year, first.month)[1] + 1):
            day = first.replace(day=n)
            row, col = divmod(first.weekday() + n - 1, 7)
            color = BLUE if day == chosen else '#EAF1FF' if day == today else WHITE
            key = button(window, lambda day=day: choose(day), str(n), color,
                         WHITE if day == chosen else BLUE if day == today else INK)
            if day > today:
                key.configure(state='disabled', cursor='arrow')
            key.grid(row=row + 2, column=col, sticky='nsew', padx=px(1), pady=px(1))

    render()
    window.bind('<Escape>', lambda e: window.destroy())
    window.bind('<Prior>', lambda e: change_month(-1))
    window.bind('<Next>', lambda e: change_month(1))
    window.update_idletasks()
    width, height = window.winfo_reqwidth(), window.winfo_reqheight()
    top = parent.winfo_toplevel()
    x = top.winfo_rootx() + (top.winfo_width() - width) // 2
    y = top.winfo_rooty() + (top.winfo_height() - height) // 2
    window.geometry(f'+{max(0, x)}+{max(0, y)}')
    window.grab_set()
    window.focus_set()
    return window


class BillDatePicker(tk.Frame):
    """Only an untouched date follows the clock across midnight."""
    def __init__(self, parent, ui, variable):
        super().__init__(parent, bg=WHITE)
        self.ui, self.variable = ui, variable
        self.entry = ttk.Entry(self, textvariable=variable, width=11,
                               font=ui.font(15, 'bold'), justify='center')
        self.entry.pack(side='left')
        self.entry.bind('<Alt-Down>', lambda event: self.open())
        self.calendar = Action(self, ui, '', self.open, kind='soft', glyph='calendar',
                               pad=8, height=37)
        self.calendar.pack(side='left', padx=ui.px(4))
        self.quick = Action(self, ui, 'Yesterday', self.yesterday, kind='soft',
                            size=14, pad=9, height=37)
        self.quick.pack(side='left')
        self.variable.trace_add('write', self._changed)
        self.today()

    def _changed(self, *_):
        self.automatic = False
        try:
            historical = parse_bill_date(self.variable.get()) < date.today()
            color = '#954700' if historical else INK
        except ValueError:
            historical, color = True, '#AE2D1D'
        self.entry.configure(foreground=color)
        self.quick.set(text='Today' if historical else 'Yesterday',
                       command=self.today if historical else self.yesterday)

    def today(self):
        self.variable.set(date.today().isoformat())
        self.automatic = True

    def yesterday(self):
        self.variable.set((date.today() - timedelta(days=1)).isoformat())

    def rollover(self):
        if self.automatic:
            if self.variable.get() != date.today().isoformat():
                self.today()
        else:
            self._changed()

    def open(self):
        return pick_date(self, self.ui, self.variable)
