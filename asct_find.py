"""Search saved sales by bill date, payment status and customer details."""
from datetime import date, timedelta
from math import fsum
import re
import tkinter as tk
from tkinter import ttk

from asct_date import pick_date
from asct_ui import Action, Panel, BLUE, EDGE, GREEN, INK, MUTED, WHITE


def find_bills(connection, term, period, day, status):
    """Use each invoice's own balance. Ledger credits only affect collections."""
    today = date.today()
    start = {'Today': today, 'Yesterday': today - timedelta(days=1),
             'Last 7 days': today - timedelta(days=6),
             'This month': today.replace(day=1)}
    sql = """SELECT i.id,i.number,i.created,COALESCE(c.name,'Walk-in Customer'),
                    i.total,i.paid,ROUND(i.total-i.paid,2),i.notes,COALESCE(c.phone,'')
             FROM invoices i LEFT JOIN customers c ON c.id=i.customer_id WHERE 1=1"""
    args = ()
    if period != 'All time':
        if period == 'Choose date':
            args = (day, day)
        else:
            since = start[period]
            args = (since.isoformat(), (since if period == 'Yesterday' else today).isoformat())
        sql += ' AND substr(i.created,1,10) BETWEEN ? AND ?'
    if status == 'Paid':
        sql += ' AND ROUND(i.total-i.paid,2)<=0'
    elif status == 'Unpaid':
        sql += ' AND ROUND(i.total-i.paid,2)>0'
    term = term.strip().casefold()
    digits = re.sub(r'\D', '', term) if re.fullmatch(r'[\d ()+.-]+', term) else ''
    for key, number, created, customer, total, paid, balance, method, phone in connection.execute(
            sql + ' ORDER BY i.id DESC', args):
        stamp = created.replace('T', ' ')
        if (not term or term in number.casefold() or term in customer.casefold()
                or term in stamp or term in str(key)
                or (digits and digits in re.sub(r'\D', '', phone))):
            yield key, number, stamp[:16], customer, total, paid, balance, method


class BillFinder(Panel):
    def __init__(self, parent, ui, changed):
        super().__init__(parent, ui, padx=14, pady=12)
        self.ui, self.changed = ui, changed
        self.period, self.status = 'All time', 'All'
        self.term, self.day = tk.StringVar(), tk.StringVar()
        search = tk.Frame(self.body, bg=WHITE)
        search.pack(fill='x')
        tk.Label(search, text='Bill no., customer or phone', bg=WHITE, fg=INK,
                 font=ui.font(14, 'bold')).pack(side='left')
        tk.Label(search, text='Ctrl+F', bg=WHITE, fg=MUTED,
                 font=ui.font(13)).pack(side='left', padx=ui.px(6))
        self.entry = ttk.Entry(search, textvariable=self.term, width=10)
        self.entry.pack(side='left', fill='x', expand=True, padx=(0, ui.px(10)))
        self.status_buttons = self.buttons(search, ('All', 'Paid', 'Unpaid'), self.set_status)
        Action(search, ui, 'Clear filters', self.clear, size=14, kind='link',
               height=36, pad=9).pack(side='right', padx=(ui.px(8), 0))
        dates = tk.Frame(self.body, bg=WHITE)
        dates.pack(fill='x', pady=ui.px(10))
        self.date_buttons = self.buttons(dates, ('All time', 'Today', 'Yesterday',
                                                 'Last 7 days', 'This month'), self.set_period, expand=True)
        self.date_buttons['Choose date'] = Action(
            dates, ui, 'Choose date', lambda: pick_date(self, ui, self.day), glyph='calendar',
            kind='line', height=35, size=14, pad=6)
        self.date_buttons['Choose date'].pack(side='left', fill='x', expand=True, padx=2)
        tk.Frame(self.body, height=1, bg=EDGE).pack(fill='x')
        summary = tk.Frame(self.body, bg=WHITE)
        summary.pack(fill='x', pady=(ui.px(8), 0))
        self.amounts = []
        for col, (title, color) in enumerate((('Bills', BLUE), ('Bill total', INK),
                                              ('Received', GREEN), ('Bill balance', '#9A4908'))):
            summary.columnconfigure(col, weight=1)
            if col:
                tk.Frame(summary, width=1, bg=EDGE).grid(row=0, column=col, sticky='nsw')
            cell = tk.Frame(summary, bg=WHITE)
            cell.grid(row=0, column=col, sticky='w', padx=ui.px(14 if col else 3))
            tk.Label(cell, text=title, bg=WHITE, fg=MUTED,
                     font=ui.font(14, 'bold')).pack(anchor='w')
            value = tk.Label(cell, bg=WHITE, fg=color, font=ui.font(21, 'bold'))
            value.pack(anchor='w')
            self.amounts.append(value)
        self.day.trace_add('write', lambda *_: self.day.get() and self.set_period('Choose date'))
        self.term.trace_add('write', lambda *_: self.changed())
        self.highlight()

    def buttons(self, parent, choices, select, expand=False):
        buttons = {}
        for key in choices:
            button = Action(parent, self.ui, key, lambda k=key: select(k),
                            kind='line', height=35, size=14, pad=7)
            button.pack(side='left', fill='x', expand=expand, padx=2)
            buttons[key] = button
        return buttons

    def highlight(self):
        for buttons, selected in ((self.date_buttons, self.period), (self.status_buttons, self.status)):
            for key, button in buttons.items():
                title = self.day.get() if key == selected == 'Choose date' else key
                button.set(kind='primary' if key == selected else 'line', text=title)

    def set_period(self, period):
        self.period = period
        self.highlight()
        self.changed()

    def set_status(self, status):
        self.status = status
        self.highlight()
        self.changed()

    def clear(self):
        self.period, self.status = 'All time', 'All'
        self.day.set('')
        self.highlight()
        self.term.set('')
        self.entry.focus_set()

    def results(self, connection, money):
        matches = list(find_bills(connection, self.term.get(), self.period, self.day.get(), self.status))
        totals = [money(fsum(row[i] for row in matches)) for i in (4, 5, 6)]
        for label, value in zip(self.amounts, [f'{len(matches):,}', *totals]):
            label.configure(text=value)
        return matches
