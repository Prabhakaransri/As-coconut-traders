"""Multi-bill cashier workflows on the seeded, disposable application."""
from contextlib import closing
from unittest.mock import patch


def _hold_item(quantity=1):
    product = 'Black Coconut'
    bill_product.set(f'{pid(product)} | {product}')
    selected_product()
    setentry(bill_qty, quantity)
    setentry(bill_rate, 65)
    add_to_cart()


def _hold_list():
    return rows('SELECT id,total FROM held_bills ORDER BY id')


def _hold_financials():
    return (stock('Black Coconut'), customer_account_position(1),
            rows('SELECT last_number FROM invoice_sequence'),
            rows('SELECT id,total,paid FROM invoices ORDER BY id'),
            rows('SELECT COUNT(*),SUM(amount) FROM payments'))


def test_hold_and_switch():
    navigate('New Bill')
    root.update()
    today = datetime.now().date()
    yesterday = (today - timedelta(days=1)).isoformat()
    initial = _hold_financials()
    assert not hold_current_bill()
    bill_customer.set('1 | Sample Customer')
    bill_calendar.yesterday()
    _hold_item(2)
    paid_text.set('30')
    bill_method.set('UPI')
    first = hold_current_bill()
    assert first and not cart and active_hold is None, errors[-1:]
    equal((bill_date.get(), bill_customer.get(), bill_method.get(), float(paid_text.get())),
          (today.isoformat(), 'Walk-in', 'Cash', 0))
    equal(_hold_list(), [(first, 130)])

    _hold_item(3)
    settle_bill()
    with patch.object(messagebox, 'askyesno', return_value=False) as prompt:
        assert not resume_held_bill(first)
        prompt.assert_called_once()
    equal((bill_customer.get(), cart_total(), float(paid_text.get())), ('Walk-in', 195, 195))
    equal(_hold_list(), [(first, 130)])
    assert resume_held_bill(first)
    second = _hold_list()[-1][0]
    equal(_hold_list(), [(first, 130), (second, 195)])
    equal((active_hold, bill_date.get(), bill_customer.get(), bill_method.get(),
           cart_total(), float(paid_text.get())),
          (first, yesterday, '1 | Sample Customer', 'UPI', 130, 30))
    _hold_item()
    equal(hold_current_bill(), first)
    equal(_hold_list(), [(first, 195), (second, 195)])
    equal(_hold_financials(), initial)
    with closing(sqlite3.connect(verified_backup(DATA / 'holds.db'))) as backup:
        equal(backup.execute('SELECT id,payload FROM held_bills ORDER BY id').fetchall(),
              rows('SELECT id,payload FROM held_bills ORDER BY id'))
    window = open_held_bills()
    root.update()
    controls = [child for frame in window.winfo_children() for child in frame.winfo_children()]
    picker = next(child for child in controls if isinstance(child, ttk.Treeview))
    equal(set(picker.get_children()), {str(first), str(second)})
    picker.selection_set(str(first))
    next(child for child in controls if isinstance(child, ttk.Button)
         and child.cget('text') == 'Resume bill').invoke()
    assert not window.winfo_exists() and active_hold == first
    iid = create_invoice(open_output=False)
    assert iid, errors[-1:]
    equal(rows('SELECT substr(created,1,10),total,paid FROM invoices WHERE id=?', (iid,)),
          [(yesterday, 195, 30)])
    equal(_hold_list(), [(second, 195)])
    assert not cart and active_hold is None and not resume_held_bill(first)
    assert resume_held_bill(second)
    equal((bill_customer.get(), cart_total(), float(paid_text.get())), ('Walk-in', 195, 195))
    assert not discard_held_bill(second)
    clear_cart()
    assert active_hold is None
    with patch.object(messagebox, 'askyesno', return_value=False):
        assert not discard_held_bill(second)
    equal(_hold_list(), [(second, 195)])
    assert discard_held_bill(second)
    equal(_hold_list(), [])
    equal(stock('Black Coconut'), initial[0] - 3)


def test_hold_atomic_checkout():
    bill_customer.set('Walk-in')
    _hold_item()
    settle_bill()
    held = hold_current_bill()
    assert held and resume_held_bill(held)
    before = list(con.iterdump())
    # A failure removing the hold must also roll back the sale, stock and payment.
    con.execute("""CREATE TEMP TRIGGER block_checkout BEFORE DELETE ON held_bills
                   BEGIN SELECT RAISE(ABORT,'hold unavailable'); END""")
    try:
        assert create_invoice(open_output=False) is None
        equal(list(con.iterdump()), before)
        equal((active_hold, cart_total()), (held, 65))
    finally:
        con.execute('DROP TRIGGER block_checkout')
    assert create_invoice(open_output=False), errors[-1:]
    equal(_hold_list(), [])
    assert active_hold is None
    test_sqlite_integrity()


def test_hold_validates_before_switch():
    bill_customer.set('Walk-in')
    _hold_item(2)
    settle_bill()
    held = hold_current_bill()
    assert held
    _hold_item()
    settle_bill()
    product = pid('Black Coconut')
    available = stock('Black Coconut')
    try:
        # The held bill no longer fits the stock. Keep the current sale intact.
        with con:
            con.execute('UPDATE products SET stock=1 WHERE id=?', (product,))
        assert not resume_held_bill(held)
        equal((active_hold, cart_total(), float(paid_text.get())), (None, 65, 65))
        equal(_hold_list(), [(held, 130)])
    finally:
        with con:
            con.execute('UPDATE products SET stock=? WHERE id=?', (available, product))
    clear_cart()
    assert discard_held_bill(held)


def test_hold_draft_interop():
    bill_customer.set('Walk-in')
    _hold_item()
    settle_bill()
    assert save_bill_draft() and DRAFT_FILE.exists()
    clear_cart()
    resume_bill_draft()
    held = hold_current_bill()
    assert held and resume_held_bill(held)
    _hold_item()
    settle_bill()
    assert save_bill_draft()
    equal(_hold_list(), [(held, 130)])
    if cart:
        clear_cart()
    assert resume_held_bill(held)
    equal((cart_total(), float(paid_text.get())), (130, 130))
    assert create_invoice(open_output=False)
    assert not DRAFT_FILE.exists() and not _hold_list()


def test_hold_protects_customer():
    # An unused customer ID can otherwise be recycled for another person's bill.
    name = 'New customer with first bill on hold'
    setentry(c_name, name)
    add_customer()
    cid = rows('SELECT id FROM customers WHERE name=?', (name,))[0][0]
    bill_customer.set(f'{cid} | {name}')
    _hold_item()

    def select_account():
        row = next(key for key in customer_tree.get_children()
                   if int(customer_tree.item(key, 'values')[0]) == cid)
        customer_tree.selection_set(row)

    def assert_protected():
        select_account()
        delete_customer()
        equal(rows('SELECT name FROM customers WHERE id=?', (cid,)), [(name,)])

    assert_protected()  # Open cart
    assert save_bill_draft()
    clear_cart()
    assert_protected()  # Legacy draft
    resume_bill_draft()
    held = hold_current_bill()
    assert held and not DRAFT_FILE.exists()
    assert_protected()  # Persisted hold
    assert resume_held_bill(held)
    equal(combo_id(bill_customer.get()), cid)
    customer_search.set(name)
    preview_before_rename = account_preview.get()
    select_account()
    corrected = 'Corrected customer name'
    setentry(c_name, corrected)
    update_customer()
    equal((bill_customer.get(), active_hold, cart_total()), (f'{cid} | {corrected}', held, 65))
    equal(account_preview.get(), preview_before_rename)
    clear_cart()
    assert resume_held_bill(held)
    equal(bill_customer.get(), f'{cid} | {corrected}')
    clear_cart()
    assert discard_held_bill(held)
    select_account()
    delete_customer()
    equal(rows('SELECT name FROM customers WHERE id=?', (cid,)), [])


for scenario in (test_hold_and_switch, test_hold_atomic_checkout,
                 test_hold_validates_before_switch, test_hold_draft_interop,
                 test_hold_protects_customer):
    check(scenario.__name__, scenario)
