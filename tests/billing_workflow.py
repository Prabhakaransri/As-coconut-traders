"""Cashier and database regressions on the seeded disposable application."""
from unittest.mock import patch
from contextlib import closing


def test_walk_in():
    cart.clear()
    customer_search.set('')
    bill_customer.set('Walk-in')
    bill_product.set(f"{pid('Black Coconut')} | Black Coconut")
    selected_product()
    setentry(bill_qty,'1')
    setentry(bill_rate,'2.675')
    add_to_cart()
    equal(cart_total(),2.68)
    before = stock('Black Coconut')
    last = con.execute('SELECT last_number FROM invoice_sequence').fetchone()
    for invalid in ('1', '3', 'NaN', '2.681', '-1'):
        paid_text.set(invalid)
        assert create_invoice() is None
        equal(stock('Black Coconut'),before)
        equal(con.execute('SELECT last_number FROM invoice_sequence').fetchone(),last)
    settle_bill()
    equal(bill_paid.get(),'2.68')
    with patch.dict(globals(),open_pdf=lambda path: (_ for _ in ()).throw(OSError('viewer missing'))):
        iid=create_invoice()
    assert iid,errors
    equal(rows('SELECT total,paid,tax_total FROM invoices WHERE id=?',(iid,)),[(2.68,2.68,0)])
    equal(stock('Black Coconut'),before-1)
    assert create_invoice() is None
    equal(stock('Black Coconut'),before-1)


def test_drafts():
    customer_search.set('00000')
    choose_bill_match(None)
    assert 'Sample Customer' in bill_customer.get()
    setentry(bill_qty,'2')
    setentry(bill_rate,'55')
    add_to_cart()
    paid_text.set('30')
    bill_method.set('UPI')
    save_bill_draft()
    original=DRAFT_FILE.read_bytes()
    stale=json.loads(original)
    stale['cart'][0]['total']=999
    DRAFT_FILE.write_text(json.dumps(stale),encoding='utf-8')
    clear_cart()
    resume_bill_draft()
    assert not cart
    DRAFT_FILE.write_bytes(original)
    bill_customer.set('Walk-in')
    add_to_cart()
    settle_bill()
    assert create_invoice()
    equal(DRAFT_FILE.read_bytes(),original)
    resume_bill_draft()
    equal(cart_total(),110)
    equal(bill_paid.get(),'30.0')
    equal(bill_method.get(),'UPI')
    assert 'Sample Customer' in bill_customer.get()
    assert create_invoice(),errors
    assert not DRAFT_FILE.exists()


def test_balance_isolation():
    with con:
        cid=con.execute("INSERT INTO customers(name) VALUES('Other account')").lastrowid
        con.execute("INSERT INTO customer_opening_balances(customer_id,amount,updated) VALUES(?,500,'2025-01-01')",(cid,))
    refresh_all()
    equal(customer_account_position(cid),(500,0))
    equal(metric_labels['due'].cget('text'),money(500))
    equal(metric_labels['extra'].cget('text'),money(420))
    assert 'Outstanding '+money(500) in summary.cget('text')
    assert 'Customer advances '+money(420) in summary.cget('text')


def test_snapshot():
    dest=verified_backup(DATA/'verified.db')
    with closing(sqlite3.connect(dest)) as backup_db:
        equal(backup_db.execute('PRAGMA integrity_check').fetchone(),('ok',))
        equal(backup_db.execute('SELECT * FROM invoices').fetchall(),rows('SELECT * FROM invoices'))
    try:verified_backup(DB)
    except ValueError:pass
    else:raise AssertionError('Live file was accepted as backup destination')
    before=dest.read_bytes()
    with patch.object(Path,'replace',side_effect=OSError('read-only destination')):
        try:verified_backup(dest)
        except OSError:pass
        else:raise AssertionError('A failed backup was reported as successful')
    equal(before,dest.read_bytes())
    test_sqlite_integrity()


def test_tabs_and_checkout():
    exceptions=[]
    with patch.object(root,'report_callback_exception',side_effect=lambda *args:exceptions.append(args)):
        root.geometry('1280x720')
        for name in tabs:
            nav.buttons[name].invoke()
            root.update()
            equal(page_title.get(),name)
        nav.buttons['New Bill'].invoke()
        root.update()
        assert bottom.winfo_rootx()+bottom.winfo_width() <= root.winfo_rootx()+root.winfo_width()
        assert bottom.winfo_rooty()+bottom.winfo_height() <= root.winfo_rooty()+root.winfo_height()
        bill_customer.set('1 | Sample Customer')
        quick_customer_payment()
        root.update()
        equal(page_title.get(),'Customer Ledger')
        equal(ledger_customer.get(),'1 | Sample Customer')
    assert not exceptions,exceptions


for fn in (test_walk_in,test_drafts,test_balance_isolation,test_snapshot,test_tabs_and_checkout):
    check(fn.__name__,fn)


def test_checkout_with_credit():
    # Sample account has 420 in advance. It must not appear as collectible.
    equal(list(collectible_invoices()),[])
    bill_customer.set('1 | Sample Customer')
    product=pid('Black Coconut')
    bill_product.set(f'{product} | Black Coconut')
    daily_product.set(bill_product.get())
    setentry(daily_price,100)
    update_daily_rate()
    equal(float(bill_rate.get()),100)
    setentry(bill_qty,10)
    add_to_cart()
    settle_bill()
    equal(bill_paid.get(),'580.00')
    assert 'Due after payment  ₹0.00' in account_preview.get(),account_preview.get()
    iid=create_invoice(open_output=False)
    assert iid,errors
    equal(bill_customer.get(),'Walk-in')
    equal(customer_account_position(1),(0,0))
    equal(list(collectible_invoices()),[])
    payment_invoice.set(f'{iid} | Stale selection')
    setentry(payment_amount,1)
    receive_payment()
    equal(customer_account_position(1),(0,0))
    equal(con.execute('SELECT paid FROM invoices WHERE id=?',(iid,)).fetchone()[0],580)


check('account_credit_applied_once',test_checkout_with_credit)
