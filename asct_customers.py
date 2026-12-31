"""Customer entry, including amounts brought forward from the previous books."""
import tkinter as tk
from tkinter import ttk
from datetime import datetime

from asct_ui import Action, Panel, EDGE, GREEN, INK, MUTED, WHITE

DUE = '#9A4708'


def write_opening(db, cid, previous, amount, backup_path=''):
    """Run inside the caller's transaction, including the original V57 columns when present."""
    if previous == amount:
        return
    stamp = datetime.now().isoformat(timespec='seconds')
    fields = ['customer_id', 'amount', 'updated']
    params = [cid, amount, stamp]
    columns = {row[1] for row in db.execute('PRAGMA table_info(customer_opening_balances)')}
    for key, value in [('old_pending', max(0, amount)), ('old_payment', 0), ('old_advance', max(0, -amount))]:
        if key in columns:
            fields.append(key)
            params.append(value)
    assignments = ','.join(f'{key}=excluded.{key}' for key in fields[1:])
    placeholders = ','.join('?' for _ in fields)
    db.execute(f"INSERT INTO customer_opening_balances({','.join(fields)}) VALUES({placeholders}) "
               f"ON CONFLICT(customer_id) DO UPDATE SET {assignments}", params)
    db.execute('''INSERT INTO customer_opening_audit(customer_id,old_amount,new_amount,changed,backup_path)
                  VALUES (?,?,?,?,?)''', (cid, previous, amount, stamp, str(backup_path)))


def directory(db):
    # Pre-aggregate each ledger independently so multiple payments never multiply invoices.
    return db.execute('''SELECT c.id,c.name,COALESCE(c.phone,''),COALESCE(c.address,''),COALESCE(c.gstin,''),
            COALESCE(o.amount,0), ROUND(COALESCE(s.due,0)-COALESCE(p.amount,0),2)
        FROM customers c
        LEFT JOIN customer_opening_balances o ON o.customer_id=c.id
        LEFT JOIN (SELECT customer_id,SUM(total-paid) due FROM invoices GROUP BY customer_id) s
            ON s.customer_id=c.id
        LEFT JOIN (SELECT customer_id,SUM(amount) amount FROM customer_payments GROUP BY customer_id) p
            ON p.customer_id=c.id
        ORDER BY c.id DESC''').fetchall()


class Customers:
    """Keep the edited customer independent of selection changes during refresh and search."""
    def __init__(self, parent, ui, money, currency, save, bill, new, delete, bulk, ledger):
        self.ui, self.money, self.currency = ui, money, currency
        self.records = {}
        self.editing = None
        self.previous = self.trading = 0
        self.main = ttk.Frame(parent)
        self.main.pack(fill='both', expand=True)
        px = ui.px
        card = Panel(self.main, ui, padx=16, pady=14)
        card.pack(fill='x', padx=10, pady=(6, 5))
        form = card.body
        form.columnconfigure(0, weight=6, uniform='contact')
        form.columnconfigure(2, weight=5, uniform='contact')
        left = tk.Frame(form, bg=WHITE)
        left.grid(row=0, column=0, sticky='nsew')
        tk.Frame(form, bg=EDGE, width=1).grid(row=0, column=1, sticky='ns', padx=px(16))
        right = tk.Frame(form, bg=WHITE)
        right.grid(row=0, column=2, sticky='nsew')
        for pane in (left, right):
            for col in (0, 1):
                pane.columnconfigure(col, weight=1, uniform='field')
        def label(parent, text, size=14, color=MUTED, bold=True):
            return tk.Label(parent, text=text, font=ui.font(size, 'bold' if bold else 'normal'),
                            fg=color, bg=WHITE, anchor='w', bd=0, padx=0, pady=0)
        self.title = label(left, 'New customer', 18, INK)
        self.title.grid(row=0, columnspan=2, sticky='w')
        label(right, 'Opening balance', 18, INK).grid(row=0, columnspan=2, sticky='w')
        self.variables = []
        self.fields = []
        def field(parent, row, col, text, color=MUTED):
            gap = (0, px(6)) if col == 0 else (px(6), 0)
            label(parent, text, 14, color).grid(row=row, column=col, sticky='w', padx=gap, pady=(px(9), px(4)))
            var = tk.StringVar()
            box = ttk.Entry(parent, textvariable=var, width=8, font=ui.font(15))
            box.grid(row=row+1, column=col, padx=gap, sticky='ew')
            self.variables.append(var)
            self.fields.append(box)
        field(left, 1, 0, 'Customer name')
        field(left, 1, 1, 'Phone')
        field(left, 3, 0, 'Address')
        field(left, 3, 1, 'GSTIN (optional)')
        field(right, 1, 0, 'Old pending (₹)', DUE)
        field(right, 1, 1, 'Unused advance (₹)', GREEN)
        label(right, 'Enter one amount or leave both blank.', 13, MUTED, False).grid(
            row=3, columnspan=2, sticky='w', pady=(px(9), px(4)))
        summary = tk.Frame(right, bg='#F0F5FC', padx=px(10), pady=px(7))
        summary.grid(row=4, columnspan=2, sticky='ew')
        self.state = label(summary, 'Settled', 14, INK)
        self.value = label(summary, '₹0.00', 17, INK)
        for child in (self.value, self.state):
            child.configure(bg=summary['bg'])
        self.value.pack(side='right')
        self.state.pack(side='left')
        for var in self.variables[-2:]:
            var.trace_add('write', self.preview)
        self.original = self.raw()
        actions = tk.Frame(form, bg=WHITE)
        actions.grid(row=1, columnspan=3, sticky='ew', pady=(px(14), 0))
        def button(parent, text, cmd, kind='line', glyph=None):
            return Action(parent, ui, text, cmd, kind=kind, size=14, height=38, pad=10, glyph=glyph)
        self.save = button(actions, 'Save Customer', save, 'primary', 'save')
        self.save.pack(side='left')
        self.bill = button(actions, 'Save & bill', bill, 'soft', 'New Bill')
        self.bill.pack(side='left', padx=px(7))
        button(actions, 'New customer', new, 'line', 'plus').pack(side='left')
        self.delete = button(actions, 'Delete', delete, 'danger')
        section = Panel(self.main, ui, padx=14, pady=12)
        section.pack(fill='both', expand=True, padx=10, pady=(5, 10))
        toolbar = tk.Frame(section.body, bg=WHITE)
        toolbar.pack(fill='x', pady=(0, px(10)))
        label(toolbar, 'Find by name or phone').pack(side='left')
        self.search = tk.StringVar()
        self.find = ttk.Entry(toolbar, width=12, textvariable=self.search)
        self.find.pack(side='left', fill='x', expand=True, padx=px(9))
        self.find.bind('<Escape>', lambda e: self.search.set(''))
        button(toolbar, 'Ledger', ledger, 'soft', 'Customer Ledger').pack(side='left', padx=(0, px(6)))
        button(toolbar, 'Bulk balances', bulk).pack(side='right')
        columns = ('ID', 'Name', 'Phone', 'Address', 'GSTIN', 'Pending', 'Advance')
        self.tree = tree = ttk.Treeview(section.body, columns=columns, show='headings', height=7,
                                        selectmode='browse', displaycolumns=('ID','Name','Phone','Pending','Advance','Address','GSTIN'))
        for name, width in zip(columns,(50, 173, 128, 124, 113, 134, 134)):
            anchor = 'e' if name in ('Pending','Advance') else 'w'
            tree.column(name, width=width, anchor=anchor, minwidth=px(42))
            tree.heading(name, text=name, anchor=anchor)
        ybar = ttk.Scrollbar(section.body, orient='vertical', command=tree.yview)
        xbar = ttk.Scrollbar(section.body, orient='horizontal', command=tree.xview)
        tree.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        ybar.pack(side='right', fill='y')
        xbar.pack(side='bottom', fill='x')
        tree.pack(fill='both', expand=True)
        tree.tag_configure('alt', background='#F6F9FC')
        self.search.trace_add('write', lambda *_: self.filter())
        ui.listen(self.preview)

    def raw(self):
        return tuple(v.get().strip() for v in self.variables)

    def dirty(self):
        return self.raw() != self.original

    def amount(self):
        pending, advance = (self.currency(v or '0') for v in self.raw()[-2:])
        if pending and advance:
            raise ValueError('Pending and advance cannot both be positive.')
        return pending - advance

    def preview(self, *_):
        try:
            net = round(self.trading+self.amount(), 2)
            label, color = (('Current due', DUE) if net > 0 else
                            ('Current advance', GREEN) if net < 0 else ('Settled', INK))
            value = self.money(abs(net))
        except ValueError:
            label, color, value = 'Check opening amount', '#AB251C', ''
        self.value.configure(text=value, fg=color)
        self.ui.locale.update(self.state, label, fg=color)

    def load(self, cid=None):
        self.editing = cid
        if cid is None:
            values = ('',)*6
            self.previous = self.trading = 0
            self.tree.selection_remove(self.tree.selection())
            self.delete.pack_forget()
        else:
            _, name, phone, addr, gst, self.previous, self.trading = self.records[cid]
            values = (name, phone, addr, gst, f'{self.previous:.2f}' if self.previous > 0 else '',
                      f'{-self.previous:.2f}' if self.previous < 0 else '')
            self.delete.pack(side='right')
        self.ui.locale.update(self.title, 'New customer' if cid is None else f'Edit customer #{cid}')
        self.save.set(text='Save Customer' if cid is None else 'Save changes')
        for var, value in zip(self.variables, values):
            var.set(value)
        self.original = self.raw()

    def refresh(self, db):
        self.records = {r[0]:r for r in directory(db)}
        if self.editing in self.records:
            self.trading = self.records[self.editing][-1]
            self.preview()
        self.filter()

    def filter(self):
        term = self.search.get().casefold().strip()
        digits = ''.join(c for c in term if c.isdigit()) if not any(c.isalpha() for c in term) else ''
        self.tree.delete(*self.tree.get_children())
        i = 0
        for cid, name, phone, addr, gst, old, trading in self.records.values():
            if (term and term not in name.casefold() and term not in phone.casefold()
                    and not (digits and digits in ''.join(c for c in phone if c.isdigit()))):
                continue
            balance = round(old+trading, 2)
            values = (cid, name, phone, addr, gst, self.money(balance) if balance>0 else '—',
                      self.money(-balance) if balance<0 else '—')
            self.tree.insert('', 'end', iid=str(cid), values=values, tags=('alt',) if i%2 else ())
            i += 1
        if self.editing is not None and self.tree.exists(str(self.editing)):
            self.tree.selection_set(str(self.editing))
