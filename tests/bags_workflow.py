"""Packing bags have one product ID across purchasing, pricing and both billing controls."""
from unittest.mock import patch

BAG = 'Packing Bag'


def _bag_key():
    return f'{pid(BAG)} | {BAG}'


def _bag_turnover():
    day = datetime.now().date().isoformat()
    return next(r[2:] for r in stock_register_rows(day) if r[0] == BAG)


def test_bag_catalog():
    root.update()
    for combo in (purchase_product, bill_product, daily_product):
        equal(list(combo['values']).count(_bag_key()), 1)
    equal(list(p_name['values']).count(BAG), 1)
    equal([product_tree.set(i, 'Unit') for i in product_tree.get_children()
           if product_tree.set(i, 'Product') == BAG], ['Nos'])
    open_bag_purchase()
    root.update()
    equal(page_title.get(), 'Packing Bags')
    bag_stock_button.invoke()
    root.update()
    equal(page_title.get(), 'Products & Stock')
    equal(selected_stock_product_id(), pid(BAG))
    assert p_unit.instate(['readonly']) and p_tax.instate(['readonly'])
    equal((p_unit.get(), float(p_tax.get())), ('Nos', 0))
    original = stock(BAG)
    setentry(p_stock, '9.00001')
    update_product()
    setentry(stock_reason, 'Stock count')
    adjust_stock()
    equal(stock(BAG), original)
    toggle_product_active()
    delete_product()
    equal(rows('SELECT name,active FROM products WHERE id=?', (pid(BAG),)), [(BAG, 1)])
    setentry(p_stock, original+4)
    setentry(p_rate, 19)
    update_product()
    equal(stock(BAG), original+4)
    equal(float(bag_rate.get()), 19)
    equal(rows('SELECT difference FROM stock_adjustments WHERE product_id=? ORDER BY id DESC LIMIT 1',
               (pid(BAG),)), [(4,)])
    p_name.set('Black Coconut')
    select_catalog_product()
    root.update()
    assert not p_unit.instate(['readonly']) and not p_tax.instate(['readonly'])


def test_bag_purchases():
    initial = stock(BAG)
    day_open, purchased, sold, closing = _bag_turnover()
    assert not v74_cart
    setentry(supplier, 'A mixed purchase')
    purchase_product.set(_bag_key())
    setentry(purchase_qty, '2.75')
    setentry(purchase_cost, '8.50')
    assert not v74_add_line()
    assert not v74_cart
    add_purchase()
    equal(stock(BAG), initial)
    setentry(purchase_qty, '12')
    assert v74_add_line()
    purchase_product.set(f"{pid('Tender Coconut')} | Tender Coconut")
    setentry(purchase_qty, '2')
    setentry(purchase_cost, '30')
    assert v74_add_line()
    setentry(purchase_paid, 140)
    v74_save_group()
    assert not v74_cart, errors[-1:]
    equal(stock(BAG), initial+12)
    equal(_bag_turnover(), (day_open, purchased+12, sold, closing+12))
    equal(rows('SELECT rate,cost FROM products WHERE id=?', (pid(BAG),)), [(19, 8.50)])
    group = rows("SELECT id FROM purchase_groups WHERE supplier='A mixed purchase'")[0][0]
    equal(rows('SELECT SUM(amount),SUM(paid) FROM purchases WHERE group_id=?', (group,)), [(162, 140)])
    item = rows('SELECT id FROM purchases WHERE group_id=? AND product_id=?', (group, pid(BAG)))[0][0]
    bag_purchase_tree.selection_set(str(item))
    before = list(con.iterdump())
    delete_selected_bag_purchase()
    equal(list(con.iterdump()), before)
    # Changing a staged quantity cannot sneak a fraction through the save path.
    v74_cart.append((pid(BAG), BAG, 1.5, 12))
    try:
        setentry(purchase_paid, 0)
        v74_save_group()
        equal(list(con.iterdump()), before)
    finally:
        v74_cart.clear()
        v74_refresh_cart()
    # The separate form takes a total by default and must keep the selling price.
    setentry(bag_supplier, 'Standalone bag supplier')
    setentry(bag_purchase_qty, '5')
    setentry(bag_purchase_cost, '45')
    save_bag_purchase()
    equal(stock(BAG), initial+17)
    equal(rows('SELECT rate,cost FROM products WHERE id=?', (pid(BAG),)), [(19, 9)])
    equal(_bag_turnover(), (day_open, purchased+17, sold, closing+17))


def test_bag_checkout():
    navigate('New Bill')
    root.update()
    bill_customer.set('Walk-in')
    bill_product.set(_bag_key())
    selected_product()
    equal((float(bill_rate.get()), float(bag_rate.get())), (19, 19))
    initial = stock(BAG)
    opening, purchased, sold, closing = _bag_turnover()
    setentry(bill_qty, '1.5')
    add_to_cart()
    setentry(bag_qty, '.5')
    add_bags_button.invoke()
    assert not cart
    setentry(bill_qty, '3')
    add_to_cart()
    setentry(bag_qty, '4')
    add_bags_button.invoke()
    equal(len(cart), 1)
    equal((cart[0]['name'], cart[0]['qty'], cart[0]['rate'], cart_total()), (BAG, 7, 19, 133))
    equal(bag_qty.get(), '')
    equal(bag_stock_label.cget('text'), f'Bags left: {initial-7:g}')
    equal(stock(BAG), initial)
    setentry(bag_qty, initial-6)
    add_bags()
    equal(cart_total(), 133)
    setentry(bag_qty, 1)
    setentry(bag_rate, 22)
    sync_sales_stock()
    equal(bag_rate.get(), '22')
    add_bags()
    equal(len(cart), 2)
    equal(cart_total(), 155)
    # Invalid draft quantities are rejected at checkout, even when their totals match.
    with patch.dict(cart[0], qty=7.5, total=142.50):
        settle_bill()
        assert not create_invoice(open_output=False)
        equal(stock(BAG), initial)
    settle_bill()
    invoice = create_invoice(open_output=False)
    assert invoice, errors[-1:]
    equal(stock(BAG), initial-8)
    equal(_bag_turnover(), (opening, purchased, sold+8, closing-8))
    equal(receipt_data(invoice)['items'], [(BAG, 7, 19, 0, 133, 'Nos'), (BAG, 1, 22, 0, 22, 'Nos')])
    equal(float(bag_rate.get()), 19)
    # Reserve every available bag in the cart. No further unit may be added.
    setentry(bag_qty, stock(BAG))
    add_bags()
    equal(bag_stock_label.cget('text'), 'Bags left: 0')
    setentry(bill_qty, 1)
    add_to_cart()
    assert 'Buy bags' in errors[-1]
    equal(sum(row['qty'] for row in cart), stock(BAG))
    clear_cart()
    equal(bag_stock_label.cget('text'), f'Bags left: {stock(BAG):g}')
    test_sqlite_integrity()


for case in (test_bag_catalog, test_bag_purchases, test_bag_checkout):
    check(case.__name__, case)
