"""Drive the actual V82 purchase, billing and recovery paths in a disposable DB."""
from unittest.mock import patch

today = datetime.now().date().isoformat()
tomorrow = (datetime.now().date()+timedelta(days=1)).isoformat()


def ledger_line(product, day=today):
    return next(row[2:] for row in stock_register_rows(day) if row[0] == product)


def buy_product(product, qty, cost=10, vendor='Stock supplier'):
    purchase_product.set(f'{pid(product)} | {product}')
    setentry(supplier, vendor)
    setentry(purchase_qty, qty)
    setentry(purchase_cost, cost)
    setentry(purchase_paid, 0)
    before = len(errors)
    add_purchase()
    assert len(errors) == before, errors[before:]
    return con.execute('SELECT MAX(id) FROM purchases').fetchone()[0]


def sell_product(product, *quantities, advance=0):
    cid = con.execute('SELECT id FROM customers LIMIT 1').fetchone()[0]
    bill_customer.set(f'{cid} | Sample Customer')
    bill_method.set('Cash')
    assert not cart
    for qty in quantities:
        cart.append(dict(pid=pid(product),name=product,qty=qty,rate=10,tax=0,total=qty*10))
    setentry(bill_paid, sum(quantities)*10+advance)
    invoice = create_invoice(open_output=False)
    assert invoice, errors
    return invoice


def test_bag_void():
    name = 'Packing Bag'
    opening, incoming, outgoing, closing = ledger_line(name)
    count = con.execute('SELECT COUNT(*) FROM stock_movement_log').fetchone()[0]
    for vendor in ['First bag supplier', 'Second bag supplier']:
        setentry(bag_supplier, vendor)
        setentry(bag_purchase_qty, 150)
        setentry(bag_purchase_cost, 300)
        save_bag_purchase()
    sale = sell_product(name, 150)
    equal(ledger_line(name), (opening, incoming+300, outgoing+150, closing+150))
    recycle_invoice(sale)
    first = con.execute("SELECT id FROM purchases WHERE supplier='First bag supplier'").fetchone()[0]
    bag_purchase_tree.selection_set(str(first))
    delete_selected_bag_purchase()
    expected = (opening, incoming+150, outgoing, closing+150)
    equal(ledger_line(name), expected)
    equal(ledger_line(name, tomorrow)[0], stock(name))
    restore_last_bag_entry()
    restore_invoice(sale)
    equal(ledger_line(name), (opening, incoming+300, outgoing+150, closing+150))
    recycle_invoice(sale)
    bag_purchase_tree.selection_set(str(first))
    delete_selected_bag_purchase()
    equal(ledger_line(name), expected)
    equal(con.execute('SELECT COUNT(*) FROM stock_movement_log').fetchone()[0], count+9)


def test_purchase_revisions():
    product = 'Tender Coconut'
    purchase = buy_product(product, 50)
    for qty in [30, 63, 63]:
        purchase_manage_tree.selection_set(str(purchase))
        with patch.object(simpledialog, 'askstring', side_effect=[str(qty),'10','0','Stock supplier']):
            v66_purchase_action('edit')
        equal(ledger_line(product), (0,qty,0,qty))
        equal(stock(product), qty)
        equal(ledger_line(product, tomorrow), (qty,0,0,qty))
    purchase_manage_tree.selection_set(str(purchase))
    v66_purchase_action('delete')
    equal(ledger_line(product), (0,0,0,0))
    equal(stock(product), 0)
    equal(ledger_line(product, tomorrow), (0,0,0,0))


def test_product_and_date_edit():
    product, other = 'Coconut Oil', 'Coconut Water'
    yesterday = (datetime.now().date()-timedelta(days=1)).isoformat()
    with con:
        con.execute("UPDATE stock_register_baseline SET started=? WHERE product_id=?", (yesterday,pid(other)))
    purchase = buy_product(product, 8)
    v67_edit_purchase(purchase)
    dlg = root.grab_current()
    frame = dlg.winfo_children()[0]
    setentry(frame.grid_slaves(row=0,column=1)[0], yesterday+'T12:34:56')
    frame.grid_slaves(row=5,column=1)[0].set(f'{pid(other)} | {other}')
    frame.grid_slaves(row=7)[0].winfo_children()[0].invoke()
    assert not dlg.winfo_exists(), errors
    equal(ledger_line(product), (0,0,0,0))
    equal(ledger_line(other, yesterday), (0,8,0,8))
    equal(ledger_line(other), (8,0,0,8))
    purchase_manage_tree.selection_set(str(purchase))
    v66_purchase_action('delete')
    equal(ledger_line(other, yesterday), (0,0,0,0))
    equal(ledger_line(other), (0,0,0,0))
    equal(stock(other), 0)


def test_grouped_payment():
    setentry(supplier, 'Grouped supplier')
    items = ['Coconut Shell','Coconut Charcoal']
    v74_cart.extend((pid(product),product,qty,10) for product,qty in zip(items,[1,10]))
    setentry(purchase_paid, 75)
    v74_save_group()
    purchases = rows("SELECT id,paid FROM purchases WHERE supplier='Grouped supplier' ORDER BY id")
    equal([paid for _,paid in purchases], [10,65])
    allocated = supplier_purchase_allocations()
    equal([allocated[i] for i,_ in purchases], [(10,0),(65,35)])
    # Historical V74 case where the group payment was entirely on line one.
    with con:
        con.executemany('UPDATE purchases SET paid=? WHERE id=?', [(75,purchases[0][0]),(0,purchases[1][0])])
    allocated = supplier_purchase_allocations()
    equal([allocated[i] for i,_ in purchases], [(10,0),(65,35)])
    equal(v66_supplier_due('Grouped supplier'), 35)


def test_stale_purchase_and_rounding():
    product = 'Coconut Copra'
    purchase = buy_product(product, 1, 2.675)
    equal(rows('SELECT amount FROM purchases WHERE id=?',(purchase,)),[(2.68,)])
    purchase_manage_tree.selection_set(str(purchase))
    def another_window(*args, **kwargs):
        with con:
            con.execute("UPDATE purchases SET supplier='Second supplier' WHERE id=?",(purchase,))
        return True
    with patch.object(messagebox,'askyesno',side_effect=another_window):
        v66_purchase_action('delete')
    assert 'purchase changed' in errors[-1]
    equal(rows('SELECT supplier FROM purchases WHERE id=?',(purchase,)),[('Second supplier',)])
    equal(stock(product), 1)
    equal(ledger_line(product), (0,1,0,1))


def test_product_baseline():
    name = 'Pollachi Coconut'
    row = next(row for row in product_tree.get_children() if product_tree.item(row,'values')[1]==name)
    product_tree.selection_set(row)
    delete_product()
    equal(rows('SELECT id FROM products WHERE name=?',(name,)),[])
    p_name.set(name)
    setentry(p_unit,'Kg')
    setentry(p_stock,'1.2345')
    add_product()
    equal(ledger_line(name), (1.2345,0,0,1.2345))
    equal(stock(name),1.2345)


def test_restore_reused_ids_and_stock():
    product = 'Big Size Coconut'
    buy_product(product, 9)
    original = sell_product(product, 4, 4, advance=10)
    recycle_invoice(original)
    replacement = sell_product(product, 3, advance=20)
    before = ledger_line(product)
    # Each line would fit in isolation. The pair exceeds the stock available.
    try:
        restore_invoice(original)
    except ValueError as exc:
        assert 'Insufficient stock' in str(exc), exc
    else:
        raise AssertionError('Restore should have rolled back')
    equal(ledger_line(product), before)
    equal(stock(product), 6)
    equal(rows('SELECT id FROM invoices WHERE id=?',(original,)), [])
    buy_product(product, 2)
    restore_invoice(original)
    equal(stock(product), 0)
    equal(ledger_line(product), (0,11,11,0))
    for iid, amount, advance in [(original,80,10), (replacement,30,20)]:
        equal(rows('SELECT amount FROM payments WHERE invoice_id=?',(iid,)),[(amount,)])
        equal(rows("""SELECT cp.amount FROM customer_payments cp JOIN invoices i
            ON cp.reference='Advance received with '||i.number WHERE i.id=?""",(iid,)),[(advance,)])
    recycle_invoice(original)
    equal(ledger_line(product), (0,11,3,8))
    equal(stock(product), 8)


def test_bulk_reset_epoch():
    with patch.object(simpledialog, 'askstring', return_value='RESET ALL'):
        reset_all_stock_and_price()
    buy_product('Fresh Coconut', 11)
    equal(ledger_line('Fresh Coconut'), (0,11,0,11))
    for name,unit,opening,incoming,outgoing,closing in stock_register_rows(today):
        equal(closing, stock(name))
        equal(closing, opening+incoming-outgoing)
        equal(ledger_line(name,tomorrow)[0], closing)
    test_sqlite_integrity()


def test_zero_turnover_after_sale_and_purchase_void():
    name = 'Packing Bag'
    equal(ledger_line(name), (0,0,0,0))
    setentry(bag_supplier, 'Bag vendor')
    setentry(bag_purchase_qty, 150)
    setentry(bag_purchase_cost, 300)
    save_bag_purchase()
    purchase = con.execute('SELECT MAX(id) FROM purchases').fetchone()[0]
    purchase_manage_tree.selection_set(str(purchase))
    with patch.object(simpledialog, 'askstring', side_effect=['100.5','2','0','Bag vendor']):
        v66_purchase_action('edit')
    assert 'whole number of bags' in errors[-1]
    equal(stock(name), 150)
    sale = sell_product(name, 150)
    equal(ledger_line(name),(0,150,150,0))
    recycle_invoice(sale)
    bag_purchase_tree.selection_set(str(purchase))
    delete_selected_bag_purchase()
    equal(ledger_line(name), (0,0,0,0))
    equal(stock(name), 0)
    test_sqlite_integrity()


for scenario in (test_bag_void, test_purchase_revisions, test_product_and_date_edit,
                 test_grouped_payment, test_stale_purchase_and_rounding, test_product_baseline,
                 test_restore_reused_ids_and_stock, test_bulk_reset_epoch,
                 test_zero_turnover_after_sale_and_purchase_void):
    check(scenario.__name__, scenario)
