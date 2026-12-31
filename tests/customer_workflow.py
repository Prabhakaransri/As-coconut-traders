"""Opening amounts entered on the Customers form in a disposable shop."""
from contextlib import closing
from unittest.mock import patch


def _customer_form(name, pending='', advance=''):
    navigate('Customers')
    root.update()
    new_customer()
    for entry, value in ((c_name, name), (c_pending, pending), (c_advance, advance)):
        setentry(entry, value)


def _select_customer(cid):
    navigate('Customers')
    root.update()
    customer_tree.selection_set(str(cid))
    root.update()
    equal(selected_customer_id(), cid)


def _sales_state():
    return [rows(f'SELECT * FROM {table} ORDER BY rowid') for table in
            ('invoices', 'invoice_items', 'invoice_sequence', 'payments', 'customer_payments', 'products')]


def _opening_audit(cid):
    return rows('''SELECT old_amount,new_amount FROM customer_opening_audit
                   WHERE customer_id=? ORDER BY id''', (cid,))


def test_create_customer_with_opening():
    before = _sales_state()
    start_due, start_credit = balance_totals()[1:]
    _customer_form('Old account', pending='123.45')
    setentry(c_phone, '0000000001')
    setentry(c_addr, 'Sample address')
    cid = add_customer()
    assert cid, errors[-1:]
    equal(rows('SELECT name,phone,address FROM customers WHERE id=?', (cid,)),
          [('Old account', '0000000001', 'Sample address')])
    equal(customer_account_position(cid), (123.45, 0))
    equal(customer_tree.set(str(cid), 'Pending'), money(123.45))
    equal(_opening_audit(cid), [(0, 123.45)])
    equal((c_name.get(), c_pending.get(), c_advance.get()), ('', '', ''))

    setentry(c_name, 'முன்பணம்')
    setentry(c_advance, '44.25')
    c_advance.focus_force()
    root.update()
    c_advance.event_generate('<Control-s>')
    root.update()
    [(credit_id,)] = rows('SELECT id FROM customers WHERE name=?', ('முன்பணம்',))
    equal(customer_account_position(credit_id), (0, 44.25))
    equal(customer_tree.set(str(credit_id), 'Advance'), money(44.25))
    equal(_opening_audit(credit_id), [(0, -44.25)])
    equal(balance_totals()[1:], (round(start_due + 123.45, 2), round(start_credit + 44.25, 2)))
    equal(_sales_state(), before)

    _customer_form('No opening')
    zero_id = add_customer()
    assert zero_id
    equal(rows('SELECT amount FROM customer_opening_balances WHERE customer_id=?', (zero_id,)), [])
    equal(_opening_audit(zero_id), [])


def test_reject_invalid_opening():
    _customer_form('Invalid account')
    before = list(con.iterdump())
    for pending, advance in [('5', '1'), ('-1', ''), ('', '-0.25'), ('abc', ''), ('', 'NaN'),
                             ('Infinity', ''), ('1.001', ''), ('', '1000000000000')]:
        setentry(c_pending, pending)
        setentry(c_advance, advance)
        assert not add_customer(), (pending, advance)
        equal(c_name.get(), 'Invalid account')
        equal(list(con.iterdump()), before)
    new_customer()


def test_customer_opening_rollback():
    _customer_form('Retry account', pending='500')
    before = list(con.iterdump())
    con.execute("""CREATE TEMP TRIGGER reject_opening BEFORE INSERT ON customer_opening_audit
                   BEGIN SELECT RAISE(ABORT, 'Cannot write audit'); END""")
    try:
        assert not add_customer()
        equal(list(con.iterdump()), before)
        equal((c_name.get(), c_pending.get()), ('Retry account', '500'))
    finally:
        con.execute('DROP TRIGGER reject_opening')
    cid = add_customer()
    assert cid, errors[-1:]
    equal(rows("SELECT id FROM customers WHERE name='Retry account'"), [(cid,)])
    equal(opening_amount(cid), 500)


def test_opening_preview_and_checkout():
    for name, due, credit, paid, net in [('Pending bill', 140, 0, 50, 190),
                                         ('Part credit', 0, 65, 35, 0),
                                         ('Unused credit', 0, 150, 0, -50)]:
        _customer_form(name, due or '', credit or '')
        cid = add_customer()
        assert cid, errors[-1:]
        navigate('New Bill')
        bill_calendar.yesterday()
        bill_customer.set(f'{cid} | {name}')
        cart[:] = [dict(pid=pid('Black Coconut'), name='Black Coconut', qty=2, rate=50, tax=0, total=100)]
        bill_method.set('Cash')
        render_cart()
        if credit:
            settle_bill()
            equal(float(paid_text.get()), paid)
        else:
            paid_text.set(str(paid))
        equal([row[1].cget('text') for row in balance_rows], [money(due), money(credit), money(abs(net))])
        preview = preview_current_bill()
        assert preview, errors[-1:]
        amounts = preview.bill.data['amounts']
        preview.destroy()
        opening_line = ('Previous pending', due) if due else ('Previous advance', -credit)
        assert opening_line in amounts, amounts
        equal(amounts[-1], ('Pending to pay' if net >= 0 else 'Available advance', abs(net)))
        iid = create_invoice(open_output=False)
        assert iid, errors[-1:]
        equal(receipt_data(iid)['amounts'], amounts)
        equal(customer_balance(cid), net)
        equal(opening_amount(cid), due-credit)
        ledger_customer.set(f'{cid} | {name}')
        ledger_period.set('All Time')
        assert refresh_ledger()
        equal(ledger_summary._totals, (due-credit, 100, paid, net))


def test_settle_old_dues_without_sale():
    _customer_form('Old dues only', pending='400')
    cid = add_customer()
    assert cid
    navigate('Customer Ledger')
    root.update()
    ledger_customer.set(f'{cid} | Old dues only')
    ledger_period.set('All Time')
    for receipt, net in ((150, 250), (270, -20)):
        setentry(ledger_amount, receipt)
        save_account_payment()
        equal(customer_balance(cid), net)
        equal(ledger_summary._totals, (400, 0, 400 - net, net))
    equal(rows('SELECT id FROM invoices WHERE customer_id=?', (cid,)), [])
    equal(_opening_audit(cid), [(0, 400)])
    _select_customer(cid)
    # The list shows current credit, while the form edits only the original balance.
    equal(customer_tree.set(str(cid), 'Advance'), money(20))
    equal(float(c_pending.get()), 400)
    equal(float(c_advance.get() or 0), 0)
    new_customer()


def test_save_and_bill():
    before = _sales_state()
    navigate('New Bill')
    bill_customer.set('1 | Sample Customer')
    bill_calendar.yesterday()
    cart[:] = [dict(pid=pid('Black Coconut'), name='Black Coconut', qty=2, rate=60, tax=0, total=120)]
    paid_text.set('5')
    render_cart()
    previous = ([dict(row) for row in cart], bill_date.get(), paid_text.get())
    new_customer_from_bill()
    root.update()
    setentry(c_name, 'Search Account')
    setentry(c_advance, 95)
    setentry(c_phone, '98765 43210')
    equal(customer_page.value.cget('text'), money(95))
    with patch.object(messagebox, 'askyesno', return_value=False):
        customer_page.bill.invoke()
    equal(rows("SELECT name FROM customers WHERE name='Search Account'"), [])
    equal(combo_id(bill_customer.get()), 1)
    customer_page.bill.invoke()
    root.update()
    equal(page_title.get(), 'New Bill')
    [(cid,)] = rows("SELECT id FROM customers WHERE name='Search Account'")
    equal(combo_id(bill_customer.get()), cid)
    equal((cart, bill_date.get(), paid_text.get()), previous)
    equal(balance_rows[1][1].cget('text'), money(95))
    equal(balance_rows[2][1].cget('text'), money(20))
    equal(_sales_state(), before)
    clear_cart()
    navigate('Customers')
    root.update()
    try:
        for query in ('9876543210', 'search acc'):
            customer_page.search.set(query)
            equal(customer_tree.get_children(), (str(cid),))
    finally:
        customer_page.search.set('')


def test_correct_opening_after_sale():
    _customer_form('Opening correction', pending='250')
    cid = add_customer()
    assert cid, errors[-1:]
    navigate('New Bill')
    bill_customer.set(f'{cid} | Opening correction')
    cart[:] = [dict(pid=pid('Black Coconut'), name='Black Coconut', qty=2, rate=60, tax=0, total=120)]
    paid_text.set('30')
    iid = create_invoice(open_output=False)
    assert iid
    previous = receipt_data(iid)['amounts']
    before = _sales_state()

    _select_customer(cid)
    equal(float(c_pending.get()), 250)
    setentry(c_phone, '0000000002')
    save_customer_form()
    equal(rows("SELECT id,phone FROM customers WHERE name='Opening correction'"), [(cid, '0000000002')])
    equal(_opening_audit(cid), [(0, 250)])

    _select_customer(cid)
    setentry(c_phone, '0000000003')
    setentry(c_pending, '')
    setentry(c_advance, '40')
    snapshot = list(con.iterdump())
    with patch.object(messagebox, 'askyesno', return_value=False):
        update_customer()
    equal(list(con.iterdump()), snapshot)

    def unavailable(*args):
        raise OSError('Disk full')

    with patch.dict(globals(), verified_backup=unavailable):
        update_customer()
    equal(list(con.iterdump()), snapshot)
    update_customer()
    equal(rows('SELECT phone FROM customers WHERE id=?', (cid,)), [('0000000003',)])
    equal(_opening_audit(cid), [(0, 250), (250, -40)])
    equal(customer_balance(cid), 50)
    equal(_sales_state(), before)
    equal(receipt_data(iid)['amounts'], previous)
    path = rows('SELECT backup_path FROM customer_opening_audit WHERE customer_id=? ORDER BY id DESC', (cid,))[0][0]
    assert Path(path).is_file()
    with closing(sqlite3.connect(path)) as backup_db:
        equal(backup_db.execute('SELECT amount FROM customer_opening_balances WHERE customer_id=?',
                               (cid,)).fetchone(), (250,))
    _select_customer(cid)
    equal(float(c_advance.get()), 40)
    new_customer()


def test_bulk_and_contact_consistency():
    _customer_form('Bulk correction', pending=120)
    cid = add_customer()
    assert cid
    show_bulk_openings()
    root.update()
    try:
        equal(opening_values[cid], [120, 0])
        opening_values[cid] = [0, 90]
        refresh_all()
        equal(opening_values[cid], [0, 90])
        with patch.object(messagebox, 'askyesno', return_value=False):
            assert not close_bulk_openings()
        equal(opening_amount(cid), 120)
        save_customer_form()
        assert not bulk_dirty()
        equal(_opening_audit(cid), [(0, 120), (120, -90)])
    finally:
        close_bulk_openings()
    _select_customer(cid)
    equal((c_pending.get(), float(c_advance.get())), ('', 90))
    new_customer()


def test_legacy_opening_columns():
    with con:
        for column in ('old_pending', 'old_payment', 'old_advance'):
            con.execute(f'ALTER TABLE customer_opening_balances ADD COLUMN {column} REAL NOT NULL DEFAULT 0')
    for name, due, credit in [('Legacy due', 18, 0), ('Legacy advance', 0, 23)]:
        _customer_form(name, due or '', credit or '')
        cid = add_customer()
        assert cid
        equal(rows('''SELECT amount,old_pending,old_payment,old_advance FROM customer_opening_balances
                      WHERE customer_id=?''', (cid,)), [(due-credit, due, 0, credit)])
    test_sqlite_integrity()


for scenario in (test_create_customer_with_opening, test_reject_invalid_opening, test_customer_opening_rollback,
                 test_opening_preview_and_checkout, test_settle_old_dues_without_sale,
                 test_save_and_bill, test_correct_opening_after_sale,
                 test_bulk_and_contact_consistency, test_legacy_opening_columns):
    check(scenario.__name__, scenario)
