"""In-memory draft review on the same checkout used by Sales and All-in-One."""
from unittest.mock import patch


def _preview_order(count=1):
    navigate('New Bill')
    bill_calendar.today()
    bill_customer.set('Walk-in')
    paid_text.set('0')
    bill_method.set('Cash')
    cart[:] = [dict(pid=pid('Black Coconut'), name='Black Coconut', qty=10,
                   rate=65, tax=0, total=650) for _ in range(count)]
    render_cart()
    root.update()


def _preview_state():
    return (con.total_changes, con.in_transaction, list(con.iterdump()),
            {p: p.read_bytes() for p in DATA.rglob('*.pdf')},
            [item.copy() for item in cart], bill_date.get(), bill_customer.get(),
            bill_method.get(), paid_text.get(), last_saved_invoice_id, len(ui._listeners))


def test_preview_walkin():
    _preview_order()
    bill_calendar.yesterday()
    before = _preview_state()
    with patch.object(Bill, 'save', side_effect=AssertionError('No PDF should be created')):
        win = preview_current_bill()
        assert isinstance(win, tk.Toplevel), errors[-1:]
        root.update()
        equal(win.bill.number, 'Draft')
        equal(win.bill.data['created'][:10], bill_date.get())
        equal(win.bill.data['items'], [('Black Coconut', 10, 65, 0, 650, 'Kg')])
        equal(win.bill.data['amounts'], [('Bill total', 650), ('Pending to pay', 650)])
        assert win.bill.data['walkin'] and win.grab_current() == win
        win.focus_force()
        root.update()
        win.event_generate('<Escape>')
        root.update()
        assert not win.winfo_exists() and not root.grab_current()
    equal(_preview_state(), before)


def test_preview_pages():
    _preview_order(25)
    paid_text.set('200')
    before = _preview_state()
    with patch.object(billing_options, 'bill_language', 'ta'), \
            patch.object(billing_options, 'app_language', 'en'), \
            patch.object(billing_options, 'paper', 'A5'):
        win = preview_current_bill()
        assert win, errors[-1:]
        try:
            root.update()
            equal((win.bill.paper, win.bill.ta, win.bill.number), ('A5', True, 'வரைவு'))
            equal(win.bill.data['amounts'][-2:], [('Paid now (Cash)', -200), ('Pending to pay', 16050)])
            assert len(win.bill.pages) > 1
            first = win.photo.width()
            win.change_page(-1)
            equal(win.page, 0)
            win.following.invoke()
            equal(win.page, 1)
            equal((win.page, win.bill.logo.mode), (1, 'L'))
            win.print_mode.invoke()
            equal((win.page, win.bill.logo.mode), (1, 'RGB'))
            assert BillingOptions(DATA).print_colour
            win.print_mode.invoke()
            equal((win.page, win.bill.logo.mode), (1, 'L'))
            assert not BillingOptions(DATA).print_colour
            win.zoom_by(2)
            root.update()
            assert win.photo.width() > first
            win.zoom_by(0)
            win.previous.invoke()
            root.update()
            equal((win.page, win.photo.width()), (0, first))
            win.back.invoke()
            assert not win.winfo_exists()
        finally:
            if win.winfo_exists():
                win.destroy()
    equal(_preview_state(), before)


def test_preview_matches_saved():
    _preview_order()
    bill_customer.set('1 | Sample Customer')
    bill_method.set('UPI')
    # Exercise the previous balance, GST, and a new advance on the same bill.
    con.execute("INSERT OR REPLACE INTO business_settings VALUES('gstin','TEST-GSTIN')")
    con.execute("UPDATE products SET tax=5 WHERE name='Black Coconut'")
    con.commit()
    cart[0].update(tax=5, total=682.50)
    paid_text.set('750')
    before = _preview_state()
    with patch.object(billing_options, 'app_language', 'ta'):
        win = preview_current_bill()
        assert win, errors[-1:]
        previewed = win.bill.data
        equal(win.bill.number, 'Draft')
        equal(win.title(), translate('Print preview') + '  ·  A6')
        win.destroy()
    equal(_preview_state(), before)
    equal(previewed['amounts'], [('Subtotal', 650), ('GST', 32.50), ('Bill total', 682.50),
        ('Previous advance', -500), ('Paid now (UPI)', -750), ('Available advance', 567.50)])
    saved = receipt_data(create_invoice(open_output=False))
    for field in previewed.keys() - {'number', 'created'}:
        equal(previewed[field], saved[field])
    assert saved['number'].startswith('ASCT/')


def test_preview_validation():
    _preview_order()
    for payment, method in [('1.234', 'Cash'), ('10', 'Credit'), ('700', 'UPI')]:
        paid_text.set(payment)
        bill_method.set(method)
        before = _preview_state()
        start = len(errors)
        assert preview_current_bill() is None
        equal(len(errors), start+1)
        equal(_preview_state(), before)
    paid_text.set('0')
    bill_date.set('invalid')
    assert preview_current_bill() is None
    bill_calendar.today()
    cart.clear()
    assert preview_current_bill() is None
    assert not root.grab_current()


check('preview_unpaid_walkin_earlier_date_escape', test_preview_walkin)
check('preview_tamil_pagination_zoom_no_writes', test_preview_pages)
check('preview_checkout_validation', test_preview_validation)
check('preview_matches_saved_with_gst_and_advance', test_preview_matches_saved)
