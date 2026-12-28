"""Exercise separate Sales and Stock processes against the same disposable shop."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time
from types import SimpleNamespace


ITEM = 'Small Size Coconut'


def _set_entry(widget, value):
    widget.delete(0, 'end')
    widget.insert(0, str(value))


def _wait(folder, stage):
    deadline = time.monotonic() + 45
    while not (folder / stage).exists():
        if (folder / 'failed').exists():
            raise RuntimeError('The other app stopped before ' + stage)
        if time.monotonic() >= deadline:
            raise TimeoutError('Timed out waiting for ' + stage)
        time.sleep(.05)


def _sales(app, folder, product):
    from asct_overview import read_overview

    app.nav.buttons['New Bill'].invoke()
    app.root.update()
    app.bill_customer.set('Walk-in')
    app.bill_product.set(product)
    app.selected_product()
    _set_entry(app.bill_qty, 2)
    _set_entry(app.bill_rate, 80)
    app.add_to_cart()
    app.bill_method.set('UPI')
    app.paid_text.set('160')
    _set_entry(app.bill_qty, '3.5')
    _set_entry(app.bill_rate, '81')
    draft = [line.copy() for line in app.cart]
    assert len(draft) == 1 and app.cart_total() == 160
    assert '108 Kg' in app.available_stock.get(), app.available_stock.get()
    (folder / 'cart-open').touch()

    _wait(folder, 'purchased')
    app.sync_linked_apps()
    app.root.update()
    assert '115 Kg' in app.available_stock.get(), app.available_stock.get()
    assert app.cart == draft and app.bill_method.get() == 'UPI'
    assert (app.bill_qty.get(), app.bill_rate.get(), app.paid_text.get()) == ('3.5', '81', '160')
    assert app.bill_customer.get() == 'Walk-in' and app.bill_product.get() == product
    # The owner sees the purchase, but the unsaved sale has no effect yet.
    view = read_overview(app.DB, '', '')
    assert next(row[2] for row in view['stock'] if row[0] == ITEM) == 117
    iid = app.create_invoice(open_output=False)
    assert iid and not app.cart
    (folder / 'invoice-saved').touch()


def _stock(app, folder, product):
    app.nav.buttons['Purchases'].invoke()
    app.root.update()
    _set_entry(app.supplier, 'Integration supplier')
    app.purchase_product.set(product)
    _set_entry(app.purchase_qty, 7)
    _set_entry(app.purchase_cost, 59)
    app.save_purchase_form()
    assert not app.v74_cart

    # Leave a purchase staged and keep the stock table visible as the bill posts.
    _set_entry(app.supplier, 'Next supplier')
    app.purchase_product.set(product)
    _set_entry(app.purchase_qty, 1)
    _set_entry(app.purchase_cost, 63)
    app.v74_add_line()
    pending = app.v74_cart.copy()
    assert len(pending) == 1
    app.nav.buttons['Products & Stock'].invoke()
    app.root.update()

    def displayed_stock():
        tree = app.product_tree
        row = next(key for key in tree.get_children() if tree.set(key, 'Product') == ITEM)
        return float(tree.set(row, 'Stock'))

    assert displayed_stock() == 117
    tree = app.product_tree
    row = next(key for key in tree.get_children() if tree.set(key, 'Product') == ITEM)
    tree.selection_set(row)
    app.root.update()
    _set_entry(app.p_stock, '121')  # An uncommitted correction must not overwrite a new sale.
    (folder / 'purchased').touch()
    _wait(folder, 'invoice-saved')
    app.sync_linked_apps()
    app.root.update()
    assert displayed_stock() == 115
    assert app.p_stock.get() == '121'
    warnings = []
    app.messagebox.showwarning = lambda title, message: warnings.append(title)
    app.update_product()
    assert warnings == ['Stock changed'], warnings
    assert app.con.execute('SELECT stock FROM products WHERE name=?', (ITEM,)).fetchone() == (115,)
    assert app.v74_cart == pending and app.supplier.get() == 'Next supplier'
    app.nav.buttons['Purchases'].invoke()
    app.root.update()
    app.v74_save_group()
    assert not app.v74_cart


def _run_child(role, folder):
    # Only the isolated workflow runner supplies this temporary shop.
    assert folder == Path(os.environ['LOCALAPPDATA']).resolve()
    assert folder.name.startswith('asct_tests_') and (folder / 'test-only').is_file()
    import tkinter.messagebox as dialogs

    def unexpected(*args, **kwargs):
        raise AssertionError(args)

    dialogs.showerror = unexpected
    dialogs.showinfo = dialogs.showwarning = lambda *a, **kw: None
    dialogs.askyesno = lambda *a, **kw: True
    dialogs.askyesnocancel = lambda *a, **kw: False
    base = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(base))
    if role == 'stock':
        _wait(folder, 'cart-open')
    ns = runpy.run_path(str(base / 'AS_Coconut_Traders_Billing.py'), init_globals={'ASCT_ROLE': role})
    app = SimpleNamespace(**ns)
    callback_errors = []
    app.root.report_callback_exception = lambda *a: callback_errors.append(a)
    try:
        assert app.ROLE == role and app.DB.resolve().is_relative_to(folder)
        sales = {'New Bill', 'Customers', 'Payments & History'}
        stock = {'Purchases', 'Products & Stock', 'Daily Stock Register'}
        visible = {app.nb.tab(key, 'text') for key in app.nb.tabs()
                   if app.nb.tab(key, 'state') != 'hidden'}
        for choices in (visible, set(app.nav.buttons)):
            required, hidden = (sales, stock) if role == 'sales' else (stock, sales)
            assert required <= choices and not (hidden & choices), (role, choices)
            assert 'Profit & Loss' not in choices
        # All pages in the selected editor must work in both languages.
        for language in ('ta', 'en'):
            app.locale.switch_language()
            assert app.billing_options.app_language == language
            for name, button in app.nav.buttons.items():
                button.invoke()
                app.root.update()
                assert app.page_title.get() == name
        pid = app.con.execute('SELECT id FROM products WHERE name=?', (ITEM,)).fetchone()[0]
        worker = _sales if role == 'sales' else _stock
        worker(app, folder, f'{pid} | {ITEM}')
        assert not callback_errors, callback_errors
    finally:
        app.root.destroy()
        app.con.close()


def test_linked_apps():
    from asct_overview import read_overview

    folder = Path(os.environ['LOCALAPPDATA']).resolve()
    assert DB.resolve().is_relative_to(folder) and folder.name.startswith('asct_tests_')
    (folder / 'test-only').touch()
    before = read_overview(DB, '', '')
    assert stock(ITEM) == 110

    def launch(role):
        script = Path(__file__).resolve().parent / 'tests' / 'apps_workflow.py'
        return subprocess.run([sys.executable, str(script), role, str(folder)],
                              env=dict(os.environ, ASCT_ROLE=role), timeout=90,
                              capture_output=True, encoding='utf-8')

    with ThreadPoolExecutor(max_workers=2) as workers:
        completed = list(workers.map(launch, ('sales', 'stock')))
    failed = [result.stdout + result.stderr for result in completed if result.returncode]
    assert not failed, '\n'.join(failed)

    after = read_overview(DB, '', '')
    equal(stock(ITEM), 116)
    row = next(row for row in after['stock'] if row[0] == ITEM)
    equal(tuple(row[2:]), (116, 63, 116 * 63))
    equal(after['purchases'] - before['purchases'], 7 * 59 + 63)
    equal(after['sales'] - before['sales'], 160)
    equal(after['stock_value'] - before['stock_value'], 116 * 63 - 110 * 55)
    # A subsequent supplier cost change cannot rewrite the saved sale's margin.
    equal(after['profit'] - before['profit'], 2 * (80 - 59))
    equal(len(after['invoices']), len(before['invoices']) + 1)
    invoice = max(after['invoices'], key=lambda r: r[0])
    equal(tuple(invoice[4:]), (160, 160, 0))
    equal(tuple(after['lines'][invoice[0]][0]), (ITEM, 2, 'Kg', 80, 0, 160))
    test_sqlite_integrity()


if __name__ == '__main__':
    role, shared_folder = sys.argv[1:]
    directory = Path(shared_folder)
    try:
        _run_child(role, directory)
    except Exception:
        if directory.name.startswith('asct_tests_') and (directory / 'test-only').is_file():
            (directory / 'failed').touch()
        raise
elif __name__ == 'test_app':
    check('linked_sales_stock_and_owner', test_linked_apps)
