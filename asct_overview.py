"""Read the local Sales and Stock database without starting either editor."""
from contextlib import closing
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import sqlite3


def _money(value):
    return Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _snapshot(con, dates):
    """Fetch related rows in one read transaction, releasing it before UI work."""
    with con:
        con.execute('BEGIN')
        has_costs = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sale_costs'"
        ).fetchone()
        period = 'substr(i.created,1,10) BETWEEN :start AND :end'
        invoices = con.execute(f"""
            SELECT i.id, i.number, i.created, COALESCE(c.name,'Walk-in Customer'),
                   i.total, i.paid, ROUND(i.total-i.paid,2), i.subtotal
            FROM invoices i LEFT JOIN customers c ON c.id=i.customer_id
            WHERE {period}
            ORDER BY replace(i.created,' ','T') DESC, i.id DESC
        """, dates).fetchall()
        # A pre-upgrade database might not even have the sale_costs table.
        cost = 's.unit_cost' if has_costs else 'NULL'
        join = 'LEFT JOIN sale_costs s ON s.item_id=l.id' if has_costs else ''
        items = con.execute(f"""
            SELECT l.invoice_id, l.description, l.qty, COALESCE(p.unit,''),
                   l.rate, l.tax_rate, l.line_total, {cost}, p.cost
            FROM invoice_items l JOIN invoices i ON i.id=l.invoice_id
            LEFT JOIN products p ON p.id=l.product_id {join}
            WHERE {period}
            ORDER BY l.id
        """, dates).fetchall()
        purchases, expenses = (
            con.execute(f"""
                SELECT COALESCE(SUM(ROUND(i.amount * 100)),0) / 100.0
                FROM {table} i WHERE {period}
            """, dates).fetchone()[0]
            for table in ('purchases', 'expenses')
        )
        # Stock is always current, even if the user filters sales to a past day.
        products = con.execute("""
            SELECT name, unit, stock, cost FROM products
            WHERE active=1 OR stock<>0 ORDER BY id
        """).fetchall()
    return invoices, items, purchases, expenses, products


def _overview(invoices, items, purchases, expenses, products):
    lines = {bill[0]: [] for bill in invoices}
    estimated = False
    missing = 0
    cogs = Decimal(0)
    for iid, desc, qty, unit, rate, tax, total, unit_cost, current_cost in items:
        lines[iid].append((desc, qty, unit, rate, tax, total))
        if unit_cost is None:
            estimated = True
            unit_cost = current_cost
        if not unit_cost:
            missing += 1
        else:
            cogs += Decimal(str(qty)) * Decimal(str(unit_cost))

    # Keep fractional rates until the end (especially per-bag costs).
    cogs = _money(cogs)
    stock = []
    stock_value = Decimal(0)
    for name, unit, qty, cost in products:
        value = Decimal(str(qty)) * Decimal(str(cost or 0))
        stock_value += value
        stock.append((name, unit, qty, cost or 0, float(_money(value))))
    sales = sum(_money(bill[4]) for bill in invoices)
    # Sales reflect the amount billed. GST is not shop revenue. Unsold purchases
    # stay in stock, so only the cost of items actually sold reduces profit.
    revenue = sum(_money(bill[7]) for bill in invoices)
    return dict(
        sales=float(sales), purchases=purchases, stock_value=float(_money(stock_value)),
        profit=float(revenue - cogs - _money(expenses)), expenses=expenses, cogs=float(cogs),
        estimated=estimated, missing_costs=missing, stock=stock,
        invoices=[bill[:7] for bill in invoices], lines=lines,
    )


class OverviewReader:
    """Poll PRAGMA data_version on one connection. No transaction stays open."""

    def __init__(self, db_path):
        self.path = Path(db_path).resolve()
        self._con = None
        self._file_id = None
        self._last = None

    def close(self):
        if self._con is not None:
            self._con.close()
            self._con = None
        self._last = None

    def _connect(self):
        # A restored file can have the same name but a different identity.
        try:
            info = self.path.stat()
        except OSError as exc:
            self.close()
            raise sqlite3.OperationalError('Billing database unavailable') from exc
        identity = (info.st_dev, info.st_ino)
        if self._file_id != identity:
            self.close()
        if self._con is None:
            self._con = sqlite3.connect(self.path.as_uri() + '?mode=ro',
                                        uri=True, timeout=0.25)
            self._con.execute('PRAGMA query_only=ON')
            self._file_id = identity
        return self._con

    def read(self, start='', end='', force=False):
        """Return a fresh report or None for an unchanged period and database."""
        for value in (start, end):
            if value and date.fromisoformat(value).isoformat() != value:
                raise ValueError('Use YYYY-MM-DD dates.')
        if start and end and start > end:
            raise ValueError('Start date must not exceed end date.')
        try:
            con = self._connect()
            version = con.execute('PRAGMA data_version').fetchone()[0]
            key = (start, end, version)
            if not force and key == self._last:
                return None
            dates = dict(start=start or '', end=end or '9999-12-31')
            rows = _snapshot(con, dates)
        except sqlite3.Error:
            # Starting Sales or Stock may still be creating the original schema.
            self.close()
            raise
        report = _overview(*rows)
        self._last = key
        return report


def read_overview(db_path, start='', end=''):
    """Read one report. Both bounds are inclusive local calendar dates."""
    with closing(OverviewReader(db_path)) as reader:
        return reader.read(start, end)
