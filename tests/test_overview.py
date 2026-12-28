"""Independent Sales / Stock writers and a read-only Owner window."""
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from asct_overview import OverviewReader, read_overview


DAY = '2026-06-10'


class OverviewTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'கணக்கு #100%.db'
        self.writer = sqlite3.connect(self.path, timeout=0.25)
        self.addCleanup(self.writer.close)
        self.reader = OverviewReader(self.path)
        self.addCleanup(self.reader.close)
        self.writer.executescript("""
            CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT, unit TEXT,
                                  stock REAL, cost REAL, active INTEGER);
            CREATE TABLE purchases(created TEXT, amount REAL);
            CREATE TABLE expenses(created TEXT, amount REAL);
            CREATE TABLE invoices(id INTEGER PRIMARY KEY, number TEXT, created TEXT,
                                  customer_id INTEGER, total REAL, paid REAL, subtotal REAL);
            CREATE TABLE invoice_items(id INTEGER PRIMARY KEY, invoice_id INTEGER,
                product_id INTEGER, description TEXT, qty REAL, rate REAL, tax_rate REAL, line_total REAL);
            INSERT INTO customers VALUES (1,'மணி');
            INSERT INTO products VALUES
                (1,'Coconut','Kg',4.5,36,1), (2,'Bag','Nos',10,2,0),
                (3,'Oil','Litre',0,60,1), (4,'Inactive','Nos',0,5,0);
            INSERT INTO purchases VALUES ('2026-06-10 00:00:00',350), ('2026-06-10',30),
                ('2026-06-09',900);
            INSERT INTO expenses VALUES ('2026-06-10T23:59:59',5), ('2026-06-11',20);
            INSERT INTO invoices VALUES
                (1,'B-1','2026-06-10T00:00:00',1,113,80,108),
                (2,'B-2','2026-06-10 23:59:59',NULL,50,50,50),
                (3,'B-3','2026-06-11T00:00:00',1,25,10,25);
            INSERT INTO invoice_items VALUES
                (1,1,1,'Coconut',2,50,5,105), (2,1,2,'Bag',2,4,0,8),
                (3,2,1,'Coconut',1,50,0,50), (4,3,1,'Coconut',0.5,50,0,25);
        """)

    def test_read_only_legacy_database_and_period_bounds(self):
        before = self.path.read_bytes()
        data = read_overview(self.path, DAY, DAY)
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(data['sales'], 163)
        self.assertEqual(data['purchases'], 380)
        self.assertEqual(data['expenses'], 5)
        self.assertEqual(data['cogs'], 112)
        self.assertEqual(data['profit'], 41)  # 158 excluding tax, minus 112 and 5
        self.assertTrue(data['estimated'])
        self.assertEqual(data['missing_costs'], 0)
        self.assertEqual(data['stock_value'], 182)
        self.assertEqual(data['stock'], [
            ('Coconut', 'Kg', 4.5, 36, 162), ('Bag', 'Nos', 10, 2, 20),
            ('Oil', 'Litre', 0, 60, 0)])
        self.assertEqual(data['invoices'], [
            (2, 'B-2', DAY+' 23:59:59', 'Walk-in Customer', 50, 50, 0),
            (1, 'B-1', DAY+'T00:00:00', 'மணி', 113, 80, 33)])
        self.assertEqual(data['lines'][1], [
            ('Coconut', 2, 'Kg', 50, 5, 105), ('Bag', 2, 'Nos', 4, 0, 8)])
        self.assertEqual(set(data['lines']), {1, 2})
        self.assertEqual(self.reader.read(end=DAY)['purchases'], 1280)
        self.assertEqual(self.reader.read(start=DAY)['sales'], 188)
        empty = self.reader.read('2030-01-01')
        self.assertEqual(empty['profit'], 0)
        self.assertEqual(empty['stock'], data['stock'])
        self.assertEqual(empty['invoices'], [])
        self.assertFalse(empty['estimated'])

    def test_cost_at_sale_survives_subsequent_purchase(self):
        self.writer.executescript("""
            CREATE TABLE sale_costs(item_id INTEGER PRIMARY KEY,unit_cost REAL);
            INSERT INTO sale_costs VALUES (1,30), (2,1.5), (3,35);
        """)
        before = self.reader.read(DAY, DAY)
        self.assertEqual(before['cogs'], 98)
        self.assertEqual(before['profit'], 55)
        self.assertFalse(before['estimated'])
        with self.writer:
            self.writer.execute("UPDATE products SET cost=40,stock=stock+10 WHERE id=1")
            self.writer.execute("INSERT INTO purchases VALUES (?,400)", (DAY,))
        after = self.reader.read(DAY, DAY)
        self.assertEqual(after['purchases'], 780)
        self.assertEqual(after['stock_value'], 600)
        self.assertEqual(after['profit'], before['profit'])
        self.assertTrue(self.reader.read()['estimated'])  # older line without snapshot
        with self.writer:
            self.writer.execute('UPDATE sale_costs SET unit_cost=0 WHERE item_id=1')
            self.writer.execute('UPDATE invoice_items SET product_id=NULL WHERE id=4')
        self.assertEqual(self.reader.read()['missing_costs'], 2)

    def test_poll_sees_only_committed_updates_and_retains_no_lock(self):
        self.reader.read()
        self.assertIsNone(self.reader.read())
        self.assertFalse(self.reader._con.in_transaction)
        self.writer.execute("UPDATE invoices SET paid=total WHERE id=1")
        self.assertIsNone(self.reader.read())
        self.writer.commit()
        self.assertEqual(self.reader.read()['invoices'][-1][-1], 0)
        self.assertIsNone(self.reader.read())
        self.assertEqual(self.reader.read(force=True)['sales'], 188)
        self.reader._con.execute('PRAGMA query_only=OFF')
        with self.assertRaises(sqlite3.OperationalError):
            self.reader._con.execute('DELETE FROM invoices')

    def test_commit_during_poll_does_not_mix_two_snapshots(self):
        self.writer.execute('PRAGMA journal_mode=WAL')
        self.reader.read()
        writes = []

        def sell_during_read(statement):
            if 'FROM invoice_items' in statement and not writes:
                with self.writer:
                    self.writer.execute("UPDATE products SET stock=3.5 WHERE id=1")
                    self.writer.execute("UPDATE invoices SET total=75,subtotal=75 WHERE id=3")
                    self.writer.execute("UPDATE invoice_items SET qty=1.5,line_total=75 WHERE id=4")
                writes.append(True)

        self.reader._con.set_trace_callback(sell_during_read)
        old = self.reader.read(force=True)
        self.assertTrue(writes)
        new = self.reader.read()
        for data, sales, quantity, stock in [(old, 188, .5, 4.5), (new, 238, 1.5, 3.5)]:
            self.assertEqual(data['sales'], sales)
            self.assertEqual(data['lines'][3][0][1], quantity)
            self.assertEqual(data['stock'][0][2], stock)

    def test_missing_file_and_invalid_dates(self):
        missing = self.path.with_name('missing.db')
        with self.assertRaises(sqlite3.OperationalError):
            read_overview(missing)
        self.assertFalse(missing.exists())
        for start, end in [('2026-02-29', ''), ('2026-06-11', DAY), ('', '10-06-2026')]:
            with self.assertRaises(ValueError):
                self.reader.read(start, end)
