"""Fixed portrait customer statements using the same paper and fonts as invoices."""
from datetime import datetime

from asct_bill import Bill, WHITE


class Statement(Bill):
    def new_page(self):
        self.page = []
        self.pages.append(self.page)
        x = self.edge
        right = self.width - x
        if len(self.pages) == 1:
            scale = min(54 / self.logo.width, 32 / self.logo.height)
            self.page.append(('logo', x, x, self.logo.width * scale, self.logo.height * scale, None, None))
            self.text(x + 61, x + 13, self.shop['shop_name'], 10, True, self.green, limit=self.area - 62)
            self.text(x + 61, x + 26, self.shop['phone'], 8, False, self.muted, limit=self.area - 62)
            self.y = x + 38
        else:
            self.text(x, x + 8, self.data['name'], 9, True, self.green, limit=self.area)
            self.y = x + 15
        self.rect(x, self.y, self.area, 22, self.green)
        self.text(x + 5, self.y + 14, self.t('Account statement'), 9, True, WHITE, limit=self.area * .46)
        self.text(right - 5, self.y + 14, self.data['period'], 8, True, WHITE, 'right', self.area * .48)
        self.y += 28

    def _heading(self):
        if self.y + 49 > self.stop:
            self.new_page()
        self.rect(self.edge, self.y, self.area, 18, self.pale)
        labels = ('தேதி', 'பற்று', 'வரவு', 'இருப்பு') if self.ta else ('Date', 'Debit', 'Credit', 'Balance')
        self.text(self.edge + 4, self.y + 12, labels[0], 8, True, self.green)
        self._amounts(labels[1:], self.y + 12, True)
        self.y += 18

    def _amounts(self, values, baseline, heading=False):
        for idx, value in enumerate(values):
            x = self.edge + self.area * (.51 + .24 * idx) - 2
            self.text(x, baseline, str(value).replace('₹', ''), 8, heading or idx == 2,
                      self.green if heading else self.ink, 'right', self.area * .23)

    def _description(self, kind, ref):
        if not self.ta:
            return f'{kind} / {ref}'
        if kind == 'Manual Opening Balance':
            return 'தொடக்க இருப்பு (பழைய பாக்கி - செலுத்திய தொகை - முன்பணம்)'
        if kind == 'Invoice':
            return 'விற்பனை பில் / ' + ref
        method, separator, detail = ref.partition(' / ')
        if kind == 'Payment':
            detail = detail.replace('Invoice ', 'பில் ', 1)
        elif detail.startswith('Advance received with ASCT/'):
            detail = 'முன்பணம் / ' + detail.removeprefix('Advance received with ')
        title = 'பில் வரவு' if kind == 'Payment' else 'கணக்கு வரவு'
        return f'{title} / {self.t(method)}{separator}{detail}'

    def _entry(self, date, kind, ref, debit, credit, balance):
        lines = self.wrap(self._description(kind, str(ref)), self.area - 8, 7.5)
        if self.y + 18 + min(len(lines), 6) * 11 > self.stop:
            self.new_page()
            self._heading()
        self.text(self.edge + 4, self.y + 11, str(date)[:10] if kind != 'Manual Opening Balance' else '—',
                  8, limit=self.area * .25 - 5)
        self._amounts((debit, credit, balance), self.y + 11)
        self.y += 14
        for line in lines:
            if self.y + 15 > self.stop:
                self.new_page()
                self._heading()
            self.text(self.edge + 4, self.y + 8, line, 7.5, False, self.muted)
            self.y += 11
        self.y += 4
        self.rect(self.edge, self.y, self.area, .45, self.line)

    def _summary(self):
        if self.y + 74 > self.stop:
            self.new_page()
        self.y += 7
        labels = (('தொடக்க இருப்பு', 'மொத்தப் பற்று', 'மொத்த வரவு', 'இறுதி இருப்பு') if self.ta else
                  ('Opening balance', 'Total debit', 'Total credit', 'Closing balance'))
        for i, (label, value) in enumerate(zip(labels, self.data['totals'])):
            last = i == 3
            if last:
                self.rect(self.edge, self.y, self.area, 21, self.green)
            y = self.y + (14 if last else 10)
            color = WHITE if last else self.ink
            self.text(self.edge + 5, y, label, 9, last, color)
            self.text(self.width - self.edge - 5, y, value, 9, True, color, 'right', self.area * .48)
            self.y += 21 if last else 15

    def _layout(self):
        self.new_page()
        self._detail('Customer', self.data['name'], True)
        self._detail('Phone', self.data['phone'])
        self.y += 4
        self._heading()
        for entry in self.data['entries']:
            self._entry(*entry)
        if not self.data['entries']:
            self.text(self.edge + 4, self.y + 15, 'பரிவர்த்தனைகள் இல்லை' if self.ta else 'No transactions', 8)
            self.y += 21
        self._summary()
        stamp = ('உருவாக்கியது' if self.ta else 'Generated') + datetime.now().strftime('  %d-%m-%Y %H:%M')
        for i, self.page in enumerate(self.pages, 1):
            y = self.height - self.edge - 16
            self.rect(self.edge, y, self.area, .65, self.line)
            self.text(self.edge, y + 12, stamp, 7.5, False, self.muted, limit=self.area * .7)
            self.text(self.width - self.edge, y + 12, f'{self.paper}     {i} / {len(self.pages)}',
                      7.5, False, self.muted, 'right')
