"""All-in-One profit report using the same dated records as Owner Dashboard."""
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
import sqlite3
import tkinter as tk
from tkinter import ttk

from asct_date import pick_date
from asct_overview import _money, _overview, _snapshot
from asct_ui import Action, Panel, WHITE, INK, MUTED, BG


def profit_report(path, start='', end=''):
    """Reconcile item totals to the recorded pre-tax sales and aggregate cost."""
    for bound in (start, end):
        if bound:
            try:
                if date.fromisoformat(bound).isoformat() != bound:
                    raise ValueError
            except ValueError:
                raise ValueError('Enter date in YYYY-MM-DD format.') from None
    if start and end and start > end:
        raise ValueError('From date must not exceed To date')
    dates = dict(start=start, end=end or '9999-12-31')
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as con:
        snapshot = _snapshot(con, dates)
    totals = _overview(*snapshot)
    invoices, items = snapshot[:2]
    sales = sum((_money(bill[7]) for bill in invoices), Decimal(0))
    by_product = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for _, name, qty, _, rate, _, _, saved, current in items:
        quantity = Decimal(str(qty))
        cost = saved if saved is not None else current
        group = by_product[name]
        group[0] += _money(quantity * Decimal(str(rate)))
        group[1] += quantity * Decimal(str(cost or 0))
    # Preserve the original header amount even for legacy invoices with incomplete lines.
    difference = sales - sum(values[0] for values in by_product.values())
    if difference:
        by_product['Unassigned'][0] += difference
    # Round cumulative costs so fractional bag prices never introduce an extra paisa.
    running = Decimal(0)
    products = []
    for name, (revenue, raw) in sorted(by_product.items(), key=lambda item: -item[1][0]):
        amount = _money(running + raw) - _money(running)
        running += raw
        products.append((name, float(revenue), float(amount), float(revenue - amount)))
    return dict(sales=float(sales), cogs=totals['cogs'], expenses=totals['expenses'],
                profit=totals['profit'], estimated=totals['estimated'],
                missing_costs=totals['missing_costs'], products=products)


def period_bounds(name):
    day = date.today()
    if name == 'All time':
        return '', ''
    if name == 'Yesterday':
        day -= timedelta(days=1)
    start = day
    if name == 'This month':
        start = day.replace(day=1)
    elif name == 'Last 7 days':
        start = day - timedelta(days=6)
    return start.isoformat(), day.isoformat()


class ProfitReport:
    """A read-only view. Date changes stay local to this page."""
    def __init__(self, parent, ui, path, money, dialogs):
        self.ui, self.path, self.money, self.dialogs = ui, path, money, dialogs
        self.report = None
        self.period = 'Today' if ui.role == 'all' else 'All time'
        px = ui.px
        filters = Panel(parent, ui, pady=12)
        filters.pack(fill='x', padx=px(12), pady=px(6))
        preset_row = tk.Frame(filters.body, bg=WHITE)
        preset_row.pack(fill='x', pady=(0, px(12)))
        self.presets = {}
        for name in ('Today', 'Yesterday', 'Last 7 days', 'This month', 'All time'):
            button = Action(preset_row, ui, name, lambda p=name: self.choose(p),
                            kind='primary' if name == self.period else 'plain',
                            height=36, size=14, pad=10)
            button.pack(side='left', padx=px(2))
            self.presets[name] = button
        fields = tk.Frame(filters.body, bg=WHITE)
        fields.pack(fill='x')
        self.start, self.end = [tk.StringVar(parent, value) for value in period_bounds(self.period)]
        self.entries = []
        for i, (label, field) in enumerate((('From (YYYY-MM-DD)', self.start), ('To (YYYY-MM-DD)', self.end))):
            col = i * 2
            fields.columnconfigure(col, weight=1)
            tk.Label(fields, text=label, bg=WHITE, fg=MUTED, font=ui.font(14,'bold')).grid(
                row=0, column=col, columnspan=2, sticky='w', pady=(0, px(4)))
            entry = ttk.Entry(fields, textvariable=field, width=13)
            entry.grid(row=1, column=col, sticky='ew')
            entry.bind('<Return>', lambda _: self.refresh())
            self.entries.append(entry)
            Action(fields, ui, '', lambda v=field: pick_date(fields, ui, v), glyph='calendar',
                   kind='soft', height=38, pad=8).grid(row=1, column=col+1, padx=(px(5),px(16)))
            field.trace_add('write', self._edited)
        Action(fields, ui, 'Apply', self.refresh, glyph='arrow').grid(row=1, column=4)
        cards = tk.Frame(parent, bg=BG)
        cards.pack(fill='x', padx=px(6))
        self.metrics = {}
        for i, (key, title) in enumerate([('sales','Sales ex GST'),('cogs','Cost of sales'),
                                         ('expenses','Expenses'),('profit','Net profit')]):
            cards.columnconfigure(i, weight=1, uniform='profit')
            color = '#50319D' if key == 'profit' else WHITE
            card = Panel(cards, ui, color=color, padx=12, pady=12)
            card.grid(row=0, column=i, sticky='nsew', padx=px(6), pady=px(6))
            caption = tk.Label(card.body, text=title, bg=color,
                               fg=WHITE if key=='profit' else MUTED, font=ui.font(14,'bold'))
            caption.pack(anchor='w')
            if key == 'profit':
                self.profit_title = caption
            value = tk.Label(card.body, text='—', bg=color, fg=WHITE if key=='profit' else INK,
                             font=ui.font(25,'bold'), anchor='w', bd=0, padx=0)
            value.pack(fill='x', pady=(px(6),0))
            value.bind('<Configure>', lambda e: self._fit(e.widget))
            self.metrics[key] = value
        self.summary = self.metrics['profit']
        details = Panel(parent, ui)
        details.pack(fill='both', expand=True, padx=px(12), pady=px(6))
        self.warning = tk.Label(details.body,bg=WHITE,fg='#954700',font=ui.font(14), anchor='w')
        self.title = tk.Label(details.body, text='Profit by product', bg=WHITE, fg=INK,
                              font=ui.font(18,'bold'))
        self.title.pack(anchor='w', pady=(0,px(8)))
        columns = ('Product','Sales ex GST','Cost of sales','Gross profit')
        self.tree = tree = ttk.Treeview(details.body, columns=columns, show='headings', height=8)
        for i, (name, width) in enumerate(zip(columns, (223,160,150,150))):
            anchor = 'w' if i==0 else 'e'
            tree.heading(name, text=name, anchor=anchor)
            tree.column(name, width=width, anchor=anchor)
        tree.tag_configure('stripe', background='#F5F8FD')
        bar = ttk.Scrollbar(details.body, orient='vertical', command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        tree.pack(fill='both', expand=True)
        self.empty = tk.Label(tree, text='No bills for this period', bg=WHITE, fg=MUTED, font=ui.font(15))
        ui.listen(self._render)

    def _edited(self, *_):
        if self.period:
            self.presets[self.period].set(kind='plain')
            self.period = None

    def choose(self, name):
        start, end = period_bounds(name)
        self.start.set(start)
        self.end.set(end)
        self.period = name
        self.presets[name].set(kind='primary')
        return self.refresh()

    def refresh(self):
        bounds = self.start.get().strip(), self.end.get().strip()
        if self.period and bounds != period_bounds(self.period):
            return self.choose(self.period)
        try:
            self.report = profit_report(self.path, *bounds)
        except (ValueError, sqlite3.Error) as exc:
            self.dialogs.showerror('Date error' if isinstance(exc, ValueError) else 'Profit & Loss', str(exc))
            return None
        self._render()
        return self.report

    def _fit(self, label):
        if label.winfo_width() > 1:
            face = self.ui.fit(label.cget('text'), label.winfo_width()-4, 25, 13)
            if str(label.cget('font')) != str(face):
                label.configure(font=face)

    def _render(self):
        report = self.report
        if report is None:
            return
        locale = self.ui.locale
        for key, label in self.metrics.items():
            label.configure(text=self.money(report[key]))
            self._fit(label)
        notice = ''
        if report['missing_costs']:
            notice = 'Some items have no cost recorded. Estimated profit may be too high.'
        elif report['estimated']:
            notice = 'Estimated profit uses current costs for older bills.'
        if notice:
            locale.update(self.warning, notice)
            self.warning.pack(before=self.title, anchor='w', pady=(0,self.ui.px(8)))
        else:
            self.warning.pack_forget()
        locale.update(self.profit_title, 'Estimated profit' if notice else 'Net profit')
        self.tree.delete(*self.tree.get_children())
        for index, (name, sales, cost, gross) in enumerate(report['products']):
            self.tree.insert('', 'end', values=(locale.text(name), self.money(sales), self.money(cost),
                                                self.money(gross)), tags=('stripe',) if index%2 else ())
        if report['products']:
            self.empty.place_forget()
        else:
            self.empty.place(relx=.5, rely=.55, anchor='center')
