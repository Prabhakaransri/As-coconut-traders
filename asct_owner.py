"""View-only owner dashboard. Sales and Purchase & Stock own all database writes."""
from datetime import date, timedelta
from pathlib import Path
import os
import sqlite3
import sys
import tkinter as tk
from tkinter import ttk

from asct_date import pick_date
from asct_display import Display, enable_native_dpi
from asct_language import Localizer
from asct_options import BillingOptions
from asct_overview import OverviewReader
from asct_ui import Action, Panel, configure, icon, BG, WHITE, INK, MUTED, BLUE, GREEN, EDGE


class OwnerLocale(Localizer):
    tamil = {
        'Owner dashboard': 'உரிமையாளர் முகப்பு',
        'Live · View only': 'நேரலை · பார்வைக்கு மட்டும்',
        'Connecting': 'இணைக்கிறது',
        'This month': 'இந்த மாதம்',
        'Stock value now': 'இருப்பு மதிப்பு',
        'Net profit': 'நிகர லாபம்',
        'Estimated profit': 'லாப மதிப்பீடு',
        'Sales details': 'விற்பனை விவரம்',
        'Find bill': 'பில் தேடு',
        'View bill': 'பில் பார்',
        'No bills for this period': 'இந்தக் காலத்தில் பில்கள் இல்லை',
        'No matching bills': 'பில் கிடைக்கவில்லை',
        'Value': 'மதிப்பு',
        'Due': 'பாக்கி',
        'GST %': 'ஜிஎஸ்டி %',
        'Open Sales or Purchase & Stock. The dashboard reconnects automatically.':
            'விற்பனை அல்லது கொள்முதல் செயலியைத் திறக்கவும். தானாக இணையும்.',
        'Older bills use current costs to estimate profit.':
            'பழைய பில்களின் லாபம் இன்றைய கொள்முதல் விலையில் கணக்கிடப்படுகிறது.',
        'Some items have no cost recorded. Estimated profit may be too high.':
            'சில பொருட்களுக்கு அடக்க விலை இல்லை. லாப மதிப்பீடு அதிகமாக இருக்கலாம்.',
    }

    def text(self, s):
        if self.options.app_language == 'ta' and s in self.tamil:
            return self.tamil[s]
        return super().text(s)


def money(value):
    return f'₹{value:,.2f}'


def quantity(value):
    return f'{value:,.4f}'.rstrip('0').rstrip('.')


def short_date(value):
    return '-'.join(reversed(value[:10].split('-')))


def table(parent, ui, columns):
    """Fit whole amounts, with scrolling when the window cannot fit all fields."""
    box = tk.Frame(parent, bg=WHITE)
    box.pack(expand=True, fill='both')
    box.columnconfigure(0, weight=1)
    box.rowconfigure(0, weight=1)
    keys = [name for name, _, _ in columns]
    tree = ttk.Treeview(box, columns=keys, show='headings', selectmode='browse', height=2)
    tree.grid(row=0, column=0, sticky='nsew')
    tree.tag_configure('stripe', background='#F5F8FD')
    for name, width, anchor in columns:
        tree.heading(name, text=name, anchor=anchor)
        tree.column(name, anchor=anchor, stretch=False, width=ui.px(width))
    for axis, row, col, sticky in [('x', 1, 0, 'ew'), ('y', 0, 1, 'ns')]:
        bar = ttk.Scrollbar(box, orient='horizontal' if axis == 'x' else 'vertical',
                            command=getattr(tree, axis+'view'))
        bar.grid(row=row, column=col, sticky=sticky)

        def scroll(first, last, bar=bar):
            bar.set(first, last)
            if float(last) - float(first) < .9999:
                bar.grid()
            else:
                bar.grid_remove()
        tree.configure(**{axis+'scrollcommand': scroll})

    def fit(event=None):
        widths = tree.min_widths.copy()
        spare = max(0, tree.winfo_width() - sum(widths))
        for i, name in enumerate(keys):
            extra = spare // (len(keys)-i)
            tree.column(name, width=widths[i]+extra)
            spare -= extra

    def replace(rows):
        selected = tree.selection()
        scroll = tree.yview()[0]
        tree.delete(*tree.get_children())
        widths = [ui.px(w) for _, w, _ in columns]
        face = ui.font(15)
        measured = {}
        for n, (key, values) in enumerate(rows):
            for j, word in enumerate(values):
                if word not in measured:
                    measured[word] = face.measure(word) + ui.px(14)
                widths[j] = max(widths[j], measured[word])
            tree.insert('', 'end', iid=str(key), values=values, tags=('stripe',) if n % 2 else ())
        tree.min_widths = widths
        fit()
        if selected and tree.exists(selected[0]):
            tree.selection_set(selected)
            tree.focus(selected[0])
            tree.yview_moveto(scroll)

    tree.replace = replace
    tree.min_widths = [ui.px(w) for _, w, _ in columns]
    tree.bind('<Configure>', fit)
    return tree


class OwnerDashboard:
    periods = ('Today', 'Yesterday', 'Last 7 days', 'This month', 'All time')

    def __init__(self, data=None):
        if data is None:
            data = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'AS_Coconut_Traders_V72_Fresh_Start'
        data = Path(data)
        data.mkdir(parents=True, exist_ok=True)
        self.reader = OverviewReader(data/'billing.db')
        self.report = None
        self.period = 'Today'
        enable_native_dpi()
        root = self.root = tk.Tk()
        root.title('ASCT Owner  |  V82.3  ·  AS Coconut Traders')
        ui = self.ui = Display(root, data)
        ui.role = 'owner'
        self.locale = ui.locale = OwnerLocale(root, ui, BillingOptions(data, role='owner'))
        configure(root, ui)
        root.geometry(f'{min(ui.px(1480),root.winfo_screenwidth()-20)}x{min(ui.px(920),root.winfo_screenheight()-80)}')
        root.minsize(760, 480)
        if os.name == 'nt':
            if getattr(sys, 'frozen', False):
                try:
                    root.iconbitmap(default=sys.executable)
                except tk.TclError:
                    pass
            root.state('zoomed')
        root.protocol('WM_DELETE_WINDOW', self.close)
        self._viewport()
        self._header()
        self._filters()
        self._cards()
        self._lists()
        self.layout_state = None
        self.page.bind('<Configure>', self._layout)
        ui.listen(self._scale)
        ui.listen(self.locale.apply)
        self._watch()

    def _viewport(self):
        """Keep every control accessible at high zoom on a small Windows display."""
        root = self.root
        root.rowconfigure(0, weight=1)
        root.columnconfigure(0, weight=1)
        canvas = tk.Canvas(root, bg=BG, highlightthickness=0, bd=0)
        canvas.grid(row=0, column=0, sticky='nsew')
        hbar = ttk.Scrollbar(root, orient='horizontal', command=canvas.xview)
        vbar = ttk.Scrollbar(root, orient='vertical', command=canvas.yview)
        canvas.configure(xscrollcommand=hbar.set, yscrollcommand=vbar.set)
        self.page = tk.Frame(canvas, bg=BG)
        page_id = canvas.create_window(0, 0, window=self.page, anchor='nw')

        def resize(event=None):
            width, height = canvas.winfo_width(), canvas.winfo_height()
            w = max(width, self.ui.px(810))
            h = max(height, self.ui.px(530))
            canvas.itemconfigure(page_id, width=w, height=h)
            canvas.configure(scrollregion=(0, 0, w, h))
            if w > width:
                hbar.grid(row=1, column=0, sticky='ew')
            else:
                hbar.grid_remove()
            if h > height:
                vbar.grid(row=0, column=1, sticky='ns')
            else:
                vbar.grid_remove()
        canvas.bind('<Configure>', resize)
        self.ui.listen(resize)

    def _label(self, parent, text, size, color=INK, weight='bold'):
        return tk.Label(parent, text=text, font=self.ui.font(size, weight), fg=color,
                        bg=parent.cget('bg') if 'bg' in parent.keys() else WHITE, padx=0, pady=0, bd=0, anchor='w')

    def _header(self):
        ui = self.ui
        header = tk.Frame(self.page, bg=WHITE)
        header.pack(fill='x')
        tk.Frame(self.page, bg=EDGE, height=1).pack(fill='x')
        self.brand = self._label(header, '', 14)
        self.brand.pack(side='left')
        title = tk.Frame(header, bg=WHITE)
        title.pack(side='left')
        self._label(title, 'AS COCONUT TRADERS', 12, '#5A3BA4').pack(anchor='w')
        self._label(title, 'Owner dashboard', 23).pack(anchor='w')
        language = Action(header, ui, 'தமிழ் / EN', self.locale.switch_language, kind='soft',
                          height=36, size=14, pad=10)
        language.pack(side='right', padx=ui.px(18))
        zoom = tk.Frame(header, bg=WHITE)
        zoom.pack(side='right')
        Action(zoom, ui, '', lambda: ui.step(-1), kind='plain', glyph='minus', pad=5, height=34).pack(side='left')
        self.zoom = Action(zoom, ui, '100%', lambda: ui.step(0), kind='plain', size=14, pad=4, height=34)
        self.zoom.pack(side='left')
        Action(zoom, ui, '', lambda: ui.step(1), kind='plain', glyph='plus', pad=5, height=34).pack(side='left')
        self.status = self._label(header, 'Connecting', 14, GREEN)
        self.status.pack(side='right', padx=ui.px(18))

    def _filters(self):
        ui = self.ui
        self.filters = tk.Frame(self.page, bg=BG)
        self.filters.pack(fill='x')
        self.buttons = {}
        for label in self.periods:
            button = Action(self.filters, ui, label, lambda p=label: self.select_period(p),
                            kind='primary' if label == 'Today' else 'plain',
                            height=37, size=14, pad=12, background=BG)
            button.pack(side='left', padx=2)
            self.buttons[label] = button
        self.day = tk.StringVar(self.root, date.today().isoformat())
        self.day.trace_add('write', lambda *_: self.select_period('Choose date'))
        self.custom = Action(self.filters, ui, '', lambda: pick_date(self.root, ui, self.day),
                             kind='line', glyph='calendar', height=37, size=14, background=BG)
        self.custom.pack(side='right')

    def _cards(self):
        ui = self.ui
        self.cards = tk.Frame(self.page, bg=BG)
        self.cards.pack(fill='x')
        self.blocks, self.metrics, self.icons = [], {}, []
        for i, (key, label, symbol, fg, tile) in enumerate([
            ('sales', 'Sales', 'sales', BLUE, '#E5EEFF'),
            ('purchases', 'Purchases', 'Purchases', '#A54904', '#FEEFD9'),
            ('stock_value', 'Stock value now', 'Products & Stock', GREEN, '#DCF7EE'),
            ('profit', 'Net profit', 'Profit & Loss', WHITE, '#7852CF'),
        ]):
            profit = key == 'profit'
            card = Panel(self.cards, ui, color='#50319D' if profit else WHITE, pady=12, padx=14)
            self.cards.columnconfigure(i, weight=1, uniform='cards')
            self.blocks.append(card)
            top = tk.Frame(card.body, bg=card.body.cget('bg'))
            top.pack(fill='x')
            badge = self._label(top, '', 14)
            badge.pack(side='left', padx=(0, ui.px(8)))
            self.icons.append((badge, symbol, fg, tile))
            title = self._label(top, label, 15, WHITE if profit else MUTED)
            title.pack(side='left')
            if profit:
                self.profit_title = title
            value = self._label(card.body, '—', 29, WHITE if profit else INK)
            value.pack(fill='x', pady=(ui.px(5), 0))
            value.bind('<Configure>', lambda e: self._fit_amount(e.widget))
            self.metrics[key] = value
        self.note = self._label(self.page, '', 14, '#904108')

    def _fit_amount(self, label):
        if label.winfo_width() > 1:
            font = self.ui.fit(label.cget('text'), label.winfo_width()-2, 29, 13)
            if str(label.cget('font')) != str(font):
                label.configure(font=font)

    def _lists(self):
        ui = self.ui
        self.lists = tk.Frame(self.page, bg=BG)
        self.lists.pack(fill='both', expand=True)
        self.lists.rowconfigure(0, weight=1)
        self.sales_panel = Panel(self.lists, ui, padx=14, pady=13)
        top = tk.Frame(self.sales_panel.body, bg=WHITE)
        top.pack(fill='x', pady=(0, ui.px(11)))
        self._label(top, 'Sales details', 19).pack(side='left')
        self.showing_stock = False
        self.to_stock = Action(top, ui, 'Current stock', self._switch_table,
                               kind='line', height=35, size=14, pad=8)
        self.view = Action(top, ui, 'View bill', self.show_sale, kind='soft', height=35, size=14, pad=11)
        self.view.pack(side='right')
        self.query = tk.StringVar(self.root)
        self.search = ttk.Entry(top, textvariable=self.query, width=17)
        self.search.pack(side='right', padx=ui.px(10))
        self._label(top, 'Find bill', 14, MUTED).pack(side='right')
        self.sales = table(self.sales_panel.body, ui, [
            ('Invoice',170,'w'), ('Date',104,'w'), ('Customer',140,'w'),
            ('Total',91,'e'), ('Paid',91,'e'), ('Due',87,'e')])
        self.empty = self._label(self.sales, '', 15, MUTED, 'normal')
        self.empty.configure(bg=WHITE)
        self.query.trace_add('write', lambda *_: self._fill_sales())
        self.sales.bind('<Double-1>', lambda e: self.show_sale() if self.sales.identify_row(e.y) else None)
        self.sales.bind('<Return>', lambda e: self.show_sale())
        self.search.bind('<Return>', lambda e: self.show_sale())
        self.stock_panel = Panel(self.lists, ui, padx=14, pady=13)
        stock_top = tk.Frame(self.stock_panel.body, bg=WHITE)
        stock_top.pack(fill='x', pady=(0, ui.px(11)))
        self.stock_title = self._label(stock_top, 'Current stock', 19)
        self.stock_title.pack(side='left')
        self.to_sales = Action(stock_top, ui, 'Sales details', self._switch_table,
                               kind='line', height=35, size=14, pad=8)
        self.stock = table(self.stock_panel.body, ui, [
            ('Product',145,'w'), ('Qty',75,'e'), ('Unit',54,'w'), ('Value',90,'e')])

    def _scale(self):
        px = self.ui.px
        self.brand.configure(image=icon('Profit & Loss', WHITE, px(44), '#6330BB', px(9)))
        self.brand.pack_configure(padx=(px(20), px(11)), pady=px(12))
        self.zoom.set(text=f'{self.ui.zoom}%')
        for badge, glyph, fg, tile in self.icons:
            badge.configure(image=icon(glyph, fg, px(33), tile, px(7)))
        self.filters.pack_configure(padx=px(18), pady=(px(15), px(8)))
        self.cards.pack_configure(padx=px(12))
        self.lists.pack_configure(padx=px(12), pady=(0, px(12)))
        for bar in (self.view.master, self.stock_title.master):
            bar.configure(height=max(px(38), self.search.winfo_reqheight()))
            bar.pack_propagate(False)
        self._layout()
        self._render()

    def _switch_table(self):
        self.showing_stock = not self.showing_stock
        self._layout()

    def _layout(self, event=None):
        px = self.ui.px
        width = self.page.winfo_width()
        narrow = width < px(1210)
        compact = width < px(900)
        state = (narrow, compact, self.ui.scale, self.showing_stock)
        if state == self.layout_state:
            return
        self.layout_state = state
        self._calendar_caption()
        for i, card in enumerate(self.blocks):
            card.grid(row=0, column=i, padx=px(6), pady=px(6), sticky='nsew')
        for button in self.buttons.values():
            button.set(pad=6 if compact else 12, size=13 if compact else 14)
        for badge, *_ in self.icons:
            if compact:
                badge.pack_forget()
            elif not badge.winfo_manager():
                badge.pack(side='left', before=badge.master.pack_slaves()[0], padx=(0, px(8)))
        if compact:
            self.status.pack_forget()
        elif not self.status.winfo_manager():
            self.status.pack(side='right', padx=px(18))
        self.lists.columnconfigure(0, weight=8, uniform='lists')
        self.lists.columnconfigure(1, weight=0 if narrow else 5, uniform='' if narrow else 'lists')
        if narrow:
            self.to_stock.pack(side='left', padx=px(12))
            self.to_sales.pack(side='left', padx=px(12))
        else:
            self.to_stock.pack_forget()
            self.to_sales.pack_forget()
        if narrow and self.showing_stock:
            self.sales_panel.grid_remove()
        else:
            self.sales_panel.grid(row=0, column=0, padx=px(6), pady=px(6), sticky='nsew')
        if narrow and not self.showing_stock:
            self.stock_panel.grid_remove()
        else:
            self.stock_panel.grid(row=0, column=int(not narrow), padx=px(6), pady=px(6), sticky='nsew')

    def _dates(self):
        today = date.today()
        if self.period == 'All time':
            return '', ''
        if self.period == 'Choose date':
            return self.day.get(), self.day.get()
        end = today - timedelta(days=int(self.period=='Yesterday'))
        start = end
        if self.period == 'Last 7 days':
            start -= timedelta(days=6)
        elif self.period == 'This month':
            start = today.replace(day=1)
        return start.isoformat(), end.isoformat()

    def select_period(self, period):
        self.period = period
        for name, button in self.buttons.items():
            button.set(kind='primary' if period == name else 'plain')
        self.refresh(force=True)

    def _watch(self):
        self.refresh()
        self.timer = self.root.after(1500, self._watch)

    def refresh(self, force=False):
        start, end = self._dates()
        try:
            report = self.reader.read(start, end, force)
        except sqlite3.Error:
            if self.report is None and not force:
                return
            report = None
        else:
            if report is None:
                return
        self.report = report
        self._render()

    def _calendar_caption(self):
        start, end = self._dates()
        display = short_date(end) if end else 'Choose date'
        if start != end:
            display = short_date(start) + ' – ' + short_date(end)
        if end and self.page.winfo_width() >= self.ui.px(1050):
            display = self.locale.text('Choose date') + '   ·   ' + display
        self.custom.set(text=display, kind='primary' if self.period=='Choose date' else 'line')

    def _render(self):
        ui, locale, report = self.ui, self.locale, self.report
        self._calendar_caption()
        locale.update(self.status, 'Live · View only' if report else 'Connecting',
                      foreground=GREEN if report else MUTED)
        note = ''
        if report is None:
            note = 'Open Sales or Purchase & Stock. The dashboard reconnects automatically.'
        elif report['missing_costs']:
            note = 'Some items have no cost recorded. Estimated profit may be too high.'
        elif report['estimated']:
            note = 'Older bills use current costs to estimate profit.'
        if note:
            locale.update(self.note, note)
            self.note.pack(before=self.lists, anchor='w', padx=ui.px(20), pady=ui.px(4))
        else:
            self.note.pack_forget()
        locale.update(self.profit_title, 'Estimated profit' if report and note else 'Net profit')
        for key, label in self.metrics.items():
            label.configure(text=money(report[key]) if report else '—')
            self._fit_amount(label)
        self._fill_sales()
        products = report['stock'] if report else []
        self.stock.replace((i, (locale.text(name), quantity(qty), locale.text(unit), money(value)))
                           for i, (name, unit, qty, cost, value) in enumerate(products))

    def _fill_sales(self):
        query = self.query.get().strip().casefold()
        bills = self.report['invoices'] if self.report else []
        values = []
        for key, number, stamp, customer, total, paid, due in bills:
            if customer == 'Walk-in Customer':
                customer = self.locale.text(customer)
            if query and query not in (number+' '+customer).casefold():
                continue
            values.append((key, (number, short_date(stamp), customer, money(total), money(paid), money(due))))
        self.sales.replace(values)
        if values:
            self.empty.place_forget()
            if not self.sales.selection():
                self.sales.selection_set(str(values[0][0]))
                self.sales.focus(str(values[0][0]))
                self.sales.yview_moveto(0)
            if not self.view.winfo_manager():
                self.view.pack(before=self.search, side='right')
        else:
            self.view.pack_forget()
            self.locale.update(self.empty, 'No matching bills' if query else 'No bills for this period')
            self.empty.place(relx=.5, rely=.62, anchor='center')

    def show_sale(self):
        selected = self.sales.selection()
        if not selected or not self.report:
            return
        key = int(selected[0])
        ui, locale = self.ui, self.locale
        win = tk.Toplevel(self.root, bg=WHITE)
        number, day, customer, total, paid, due = self.sales.item(selected[0], 'values')
        win.title(f'ASCT Owner  ·  {number}')
        win.transient(self.root)
        box = tk.Frame(win, bg=WHITE)
        box.pack(fill='both', expand=True, padx=ui.px(20), pady=ui.px(16))
        self._label(box, f'{number}    ·    {day}', 19).pack(anchor='w')
        name = self._label(box, customer, 16, MUTED)
        name.pack(anchor='w', pady=(ui.px(5), ui.px(14)))
        rows = table(box, ui, [('Product',195,'w'),('Qty',90,'e'),('Unit',65,'w'),
                               ('Rate',96,'e'),('GST %',73,'e'),('Total',115,'e')])
        rows.replace((i, (locale.text(item), quantity(qty), locale.text(unit), quantity(rate),
                          quantity(tax or 0), money(amount)))
                     for i, (item, qty, unit, rate, tax, amount) in enumerate(self.report['lines'][key]))
        footer = tk.Frame(box, bg=WHITE)
        footer.pack(fill='x', pady=(ui.px(14), 0))
        for title, amount in [('Total',total), ('Paid',paid), ('Due',due)]:
            self._label(footer, title, 14, MUTED).pack(side='left')
            self._label(footer, amount, 16).pack(side='left', padx=(ui.px(5),ui.px(18)))
        ttk.Button(footer, text='Close', command=win.destroy).pack(side='right')
        locale.walk(win)
        win.bind('<Escape>', lambda e: win.destroy())
        w = min(ui.px(845), self.root.winfo_width())
        h = min(ui.px(515), self.root.winfo_height())
        x = self.root.winfo_rootx() + (self.root.winfo_width()-w)//2
        y = self.root.winfo_rooty() + (self.root.winfo_height()-h)//2
        win.geometry(f'{w}x{h}+{max(0,x)}+{max(0,y)}')
        win.grab_set()
        win.focus_set()
        return win

    def close(self):
        self.root.after_cancel(self.timer)
        self.reader.close()
        self.root.destroy()


if __name__ == '__main__':
    OwnerDashboard().root.mainloop()
