"""Runs inside a fresh sample app via RUN_AUTOMATED_TESTS.py. Never opens WhatsApp."""
from contextlib import closing, contextmanager
from unittest.mock import patch, Mock


@contextmanager
def isolated_closing():
    """All mutations run on a second copy of the disposable sample database."""
    with tempfile.TemporaryDirectory(dir=DATA) as directory:
        folder=Path(directory)
        db=folder/'sample-copy.db'
        with closing(sqlite3.connect(db)) as clone:
            con.backup(clone)
            clone.execute('PRAGMA foreign_keys=ON')
            with patch.dict(globals(),con=clone,DB=db,DATA=folder,BACKUP_DIR=folder,
                            CLOSING_DIR=folder,V81_RESET_BACKUPS=folder,
                            DRAFT_FILE=folder/'draft.json',V81_SECURITY_DIR=folder,
                            V81_PIN_FILE=folder/'pin.json',v63_clipboard=Mock()), \
                    patch.object(webbrowser,'open',return_value=True) as browser, \
                    patch.object(messagebox,'askokcancel',return_value=True), \
                    patch.object(messagebox,'askyesno',return_value=True), \
                    patch.object(root,'destroy') as destroy:
                yield browser,destroy


def test_historical_collections():
    with isolated_closing():
        day='2001-02-03'
        cid=con.execute('SELECT id FROM customers').fetchone()[0]
        with con:
            for customer,bill,total in [(cid,'C1',100),(None,'W1',20)]:
                iid=con.execute('''INSERT INTO invoices(number,customer_id,created,subtotal,tax_total,total,paid)
                    VALUES(?,?,?,?,0,?,?)''',(bill,customer,day,total,total,total)).lastrowid
                con.execute('''INSERT INTO invoice_items(invoice_id,product_id,description,qty,rate,tax_rate,line_total)
                    VALUES(?,?,'Packing Bag',1,?,0,?)''',(iid,pid('Packing Bag'),total,total))
                con.execute('INSERT INTO payments(invoice_id,created,amount) VALUES(?,?,20)',(iid,day))
                if customer:
                    con.execute("INSERT INTO payments(invoice_id,created,amount) VALUES(?,'2001-02-04',80)",(iid,))
            con.execute("INSERT INTO customer_payments(customer_id,created,amount,method) VALUES(?,?,5,'UPI')",(cid,day))
            con.execute("INSERT INTO supplier_payments(supplier,created,amount) VALUES('Supplier',?,10)",(day,))
            con.execute("INSERT INTO expenses(created,description,amount) VALUES(?,'Transport',2)",(day,))
        totals=daily_closing_totals(day)
        equal(totals['Total collection'],45)
        equal(totals['Net receipts less supplier payments and expenses'],33)
        summary='\n'.join(v63_split_sections(v63_report(day)[0]))
        for expected in ('Total recorded collection Rs 45.00','Walk-in | Bill Rs 20.00 | Collected Rs 20.00',
                         'Sample Customer | Bill Rs 100.00 | Collected Rs 25.00','Sample Customer pending Rs 75.00',
                         'Packing Bag 2 Nos  Rs 120.00','Supplier | Paid Rs 10.00 | Advance Rs 10.00'):
            assert expected in summary,(expected,summary)
        tomorrow='\n'.join(v63_split_sections(v63_report('2001-02-04')[0]))
        assert 'Sample Customer advance Rs 5.00' in tomorrow
        with con:con.execute("UPDATE invoices SET paid=99 WHERE number='C1'")
        assert any('payment history' in alert for alert in v63_report(day)[1])


def test_owner_confirmation():
    day=closing_now().date().isoformat()
    closing_date.set(day)
    with isolated_closing() as (browser,_):
        with patch.dict(globals(),automatic_backup=Mock(side_effect=OSError('full disk'))):
            v63_prepare_report()
            browser.assert_not_called()
        with patch.object(messagebox,'askyesno',return_value=False):
            v63_prepare_report()
            equal(v64_report_state(day),'unsent')
        browser.assert_called_once_with('https://web.whatsapp.com/send?phone='+OWNER_WHATSAPP)
        assert v63_clipboard.called
        v63_prepare_report()
        equal(v64_report_state(day),'confirmed')
        with con:
            con.execute("INSERT INTO expenses(created,description,amount) VALUES(?,'Test',1)",(day,))
        equal(v64_report_state(day),'revised')
        v63_prepare_report()
        with con:con.execute("DELETE FROM expenses WHERE description='Test'")
        equal(v64_report_state(day),'revised')
        parts=v63_split_sections([['Report | '+day],['A'*7100]])
        assert len(parts)>1 and all(len(part)<=3500 for part in parts)
        equal(''.join(part.split('\n',1)[1] for part in parts).count('A'),7100)


def test_closing_reminder():
    instant=closing_now()
    equal(instant.utcoffset(),timedelta(hours=5,minutes=30))
    with isolated_closing() as (browser,destroy), \
            patch.dict(globals(),_v81_last_closing_reminder_day=None,closing_now=Mock(return_value=instant.replace(hour=23,minute=30))), \
            patch.object(root,'after'), patch.object(messagebox,'showwarning') as warning:
        v61_reminder()
        v61_reminder()
        warning.assert_called_once()
        with patch.object(messagebox,'askyesnocancel',return_value=None):
            v61_shutdown()
            destroy.assert_not_called()
        with patch.object(messagebox,'askyesnocancel',return_value=False):
            v61_shutdown()
            destroy.assert_called_once()
        browser.assert_not_called()


def test_owner_reset_safety():
    with isolated_closing() as (browser,destroy):
        pin='123456'
        confirm='RESET ALL BUSINESS DATA'
        with patch.object(simpledialog,'askstring',return_value=pin):
            v81_setup_pin()
        with patch.object(simpledialog,'askstring',return_value='wrong') as prompt:
            for _ in range(6):v81_reset_business_data()
            equal(prompt.call_count,5)
        with patch('time.time',return_value=4102444800), \
                patch.object(simpledialog,'askstring',side_effect=[pin,'CANCEL']):
            v81_reset_business_data()
        with patch.dict(globals(),verified_backup=Mock(side_effect=OSError('backup failed'))), \
                patch.object(simpledialog,'askstring',side_effect=[pin,confirm]):
            v81_reset_business_data()
        destroy.assert_not_called()
        assert not list(DATA.glob('ASCT_PRE_RESET_*.db'))
        equal(rows('SELECT COUNT(*) FROM customers'),[(1,)])
        original=rows('SELECT * FROM invoices')
        settings=rows('SELECT * FROM business_settings')
        sequence=rows('SELECT last_number FROM invoice_sequence')
        assert sequence[0][0]>0
        assert rows('SELECT 1 FROM stock_postings LIMIT 1')
        with con:
            con.execute('INSERT INTO stock_reset_cutoffs VALUES(1000,0)')
        DRAFT_FILE.write_text('draft',encoding='utf-8')
        with patch.object(simpledialog,'askstring',side_effect=[pin,confirm]):
            v81_reset_business_data()
        destroy.assert_called_once()
        browser.assert_not_called()
        equal(rows('PRAGMA foreign_keys'),[(1,)])
        equal(rows('PRAGMA foreign_key_check'),[])
        equal(rows('SELECT * FROM invoices'),[])
        equal(rows('SELECT last_number FROM invoice_sequence'),sequence)
        equal(rows('SELECT COUNT(*),SUM(stock) FROM products'),[(15,0)])
        equal(rows('SELECT COUNT(*),SUM(initial_qty) FROM stock_register_baseline'),[(15,0)])
        equal(rows('SELECT * FROM stock_postings'),[])
        equal(rows('SELECT * FROM stock_reset_cutoffs'),[])
        equal(rows('SELECT * FROM stock_register_movements'),[])
        equal(rows('SELECT * FROM business_settings'),settings)
        assert v81_verify_pin(pin)
        snapshot,=DATA.glob('ASCT_PRE_RESET_*.db')
        assert not DRAFT_FILE.exists()
        equal(snapshot.with_suffix('.draft.json').read_text(encoding='utf-8'),'draft')
        with closing(sqlite3.connect(snapshot)) as source,closing(sqlite3.connect(':memory:')) as restored:
            source.backup(restored)
            equal(restored.execute('PRAGMA integrity_check').fetchall(),[('ok',)])
            equal(restored.execute('PRAGMA foreign_key_check').fetchall(),[])
            equal(restored.execute('SELECT * FROM invoices').fetchall(),original)


check('historical_daily_collections',test_historical_collections)
check('owner_confirmation_and_revisions',test_owner_confirmation)
check('closing_reminder_and_exit',test_closing_reminder)
check('owner_pin_lockout_reset_and_restore',test_owner_reset_safety)
