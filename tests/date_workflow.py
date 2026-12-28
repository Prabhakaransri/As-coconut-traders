"""Exercise the editable sale date through the same widgets and database as the cashier."""
from unittest.mock import patch

from asct_overview import read_overview
from pypdf import PdfReader

today = datetime.now().date()
yesterday = (today - timedelta(days=1)).isoformat()
item = 'Black Coconut'


def date_item():
    assert not cart
    bill_product.set(f'{pid(item)} | {item}')
    selected_product()
    setentry(bill_qty, 2)
    setentry(bill_rate, 65)
    add_to_cart()
    equal(cart_total(), 130)


def test_calendar():
    navigate('New Bill')
    root.update()
    equal(bill_date.get(), today.isoformat())
    bill_calendar.quick.invoke()
    equal(bill_date.get(), yesterday)
    equal(bill_calendar.quick.text, 'Today')
    bill_calendar.quick.invoke()
    equal(bill_date.get(), today.isoformat())
    # Navigate one month back, click the 15th, then cancel the next popup.
    for language in ('en', 'ta'):
        with patch.object(billing_options, 'app_language', language):
            window = bill_calendar.calendar.invoke()
            root.update()
            window.grid_slaves(row=0, column=0)[0].invoke()
            next(w for w in window.winfo_children()
                 if isinstance(w, tk.Button) and w.cget('text') == '15').invoke()
            picked = (today.replace(day=1) - timedelta(days=1)).replace(day=15).isoformat()
            equal(bill_date.get(), picked)
            window = bill_calendar.open()
            window.destroy()
            equal(bill_date.get(), picked)
            bill_calendar.today()
    # On both sides of the responsive layout the account button stays visible.
    for width in (920, 1440):
        root.geometry(f'{width}x850')
        root.update()
        assert bill_calendar.winfo_ismapped() and account_action.winfo_ismapped()
        assert bill_calendar.winfo_x() + bill_calendar.winfo_width() <= account_action.winfo_x()
        assert account_action.winfo_x() + account_action.winfo_width() <= customer_fields.winfo_width()


def test_reject_bad_dates():
    date_item()
    bill_customer.set('Walk-in')
    bill_method.set('Cash')
    paid_text.set('130')
    before = list(con.iterdump())
    for bad in ('', '2024-02-30', '2025-1-1', '20250101', (today + timedelta(days=1)).isoformat()):
        setentry(bill_calendar.entry, bad)
        equal(account_preview.get(), 'Invalid date')
        assert not create_invoice(open_output=False)
        assert not save_bill_draft()
        equal(list(con.iterdump()), before)
        equal(cart_total(), 130)
        equal(bill_date.get(), bad)
        assert not DRAFT_FILE.exists()
    clear_cart()
    equal(bill_date.get(), today.isoformat())


def test_backdated_sale():
    prior = (today - timedelta(days=2)).isoformat() + 'T10:00:00'
    later = today.isoformat() + 'T00:00:00'
    with con:
        cid = con.execute("INSERT INTO customers(name) VALUES('Historical customer')").lastrowid
        con.execute('INSERT INTO customer_opening_balances VALUES(?,?,?)', (cid, 20, prior))
        old = con.execute("""INSERT INTO invoices(number,customer_id,created,subtotal,tax_total,total,paid)
            VALUES('Previous sale',?,?,200,0,200,200)""", (cid, prior)).lastrowid
        con.executemany('INSERT INTO payments(invoice_id,created,amount) VALUES(?,?,?)',
                        [(old, prior, 80), (old, later, 120)])
        con.execute("INSERT INTO customer_payments(customer_id,created,amount,method) VALUES(?,?,500,'UPI')",
                    (cid, later))
    refresh_all()
    bill_customer.set(f'{cid} | Historical customer')
    date_item()
    settle_bill()
    equal(bill_paid.get(), '0.00')
    bill_calendar.yesterday()
    equal(balance_rows[0][1].cget('text'), money(140))
    settle_bill()
    equal(bill_paid.get(), '130.00')
    bill_method.set('UPI')
    paid_text.set('155')
    assert save_bill_draft()
    saved = json.loads(DRAFT_FILE.read_text(encoding='utf-8'))
    equal(saved['bill_date'], yesterday)
    clear_cart()
    equal(bill_date.get(), today.isoformat())
    resume_bill_draft()
    equal(bill_date.get(), yesterday)
    equal(bill_method.get(), 'UPI')
    equal(cart_total(), 130)
    before, current = stock(item), daily_closing_totals(today.isoformat())
    seq = rows('SELECT last_number FROM invoice_sequence')[0][0]
    iid = create_invoice(open_output=False)
    assert iid, errors[-1:]
    assert not DRAFT_FILE.exists() and not cart
    equal(bill_date.get(), today.isoformat())
    equal(stock(item), before - 2)
    number, stamp, due, advance = rows(
        'SELECT number,created,opening_due,opening_advance FROM invoices WHERE id=?', (iid,))[0]
    equal((due, advance), (140, 0))
    equal(stamp[:10], yesterday)
    equal(number, f"ASCT/{yesterday.replace('-', '')}/{seq+1:05d}")
    equal(rows('SELECT created,amount FROM payments WHERE invoice_id=?', (iid,)), [(stamp, 130)])
    equal(rows('SELECT created,amount FROM customer_payments WHERE reference=?',
               ('Advance received with ' + number,)), [(stamp, 25)])
    equal(daily_closing_totals(today.isoformat()), current)
    report = daily_closing_totals(yesterday)
    equal((report['Sales'], report['Total collection']), (130, 155))
    overview = read_overview(DB, yesterday, yesterday)
    equal(overview['sales'], 130)
    equal(overview['invoices'][0][:3], (iid, number, stamp))
    equal(next(r[4] for r in stock_register_rows(yesterday) if r[0] == item), 2)
    equal(next(r[5] for r in stock_register_rows(today.isoformat()) if r[0] == item), before - 2)
    for paper, language in [('A5', 'ta'), ('A6', 'en')]:
        with patch.object(billing_options, 'paper', paper), patch.object(billing_options, 'bill_language', language):
            printed = PdfReader(save_invoice_pdf(iid)).pages[0].extract_text()
            assert yesterday in printed and number in printed, printed
    recycle_invoice(iid)
    equal(stock(item), before)
    restore_invoice(iid)
    equal(stock(item), before - 2)
    equal(next(r[4] for r in stock_register_rows(yesterday) if r[0] == item), 2)
    test_sqlite_integrity()


def test_legacy_draft_and_reset():
    date_item()
    paid_text.set('130')
    assert save_bill_draft()
    data = json.loads(DRAFT_FILE.read_text(encoding='utf-8'))
    del data['bill_date']
    DRAFT_FILE.write_text(json.dumps(data), encoding='utf-8')
    bill_calendar.yesterday()
    resume_bill_draft()
    equal(bill_date.get(), today.isoformat())
    with con:
        rid = con.execute("INSERT INTO bulk_product_resets VALUES(NULL,?,'',1,'Reset')",
                          (today.isoformat(),)).lastrowid
        con.execute('INSERT INTO bulk_product_reset_items VALUES(NULL,?,?,?,0,0,0,0,0,0)',
                    (rid, pid(item), item))
    bill_calendar.yesterday()
    before = list(con.iterdump())
    assert not create_invoice(open_output=False)
    assert 'stock reset' in errors[-1]
    equal(list(con.iterdump()), before)
    equal(cart_total(), 130)
    equal(bill_date.get(), yesterday)
    clear_cart()


for scenario in (test_calendar, test_reject_bad_dates, test_backdated_sale, test_legacy_draft_and_reset):
    check(scenario.__name__, scenario)
