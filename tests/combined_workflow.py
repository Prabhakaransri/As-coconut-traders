"""Switch from All-in-One to Sales on one disposable shop and check both ledgers."""
from datetime import date, timedelta
import os
from pathlib import Path
import subprocess
import sys
import traceback

ITEM = 'Small Size Coconut'


def _enter(widget, value):
    widget.delete(0, 'end')
    widget.insert(0, str(value))


def _combined(app, day):
    pages = ('Dashboard', 'New Bill', 'Purchases', 'Purchase history',
             'Products & Stock', 'Payments & History', 'Profit & Loss')
    visible = {app.nb.tab(tab, 'text') for tab in app.nb.tabs() if app.nb.tab(tab, 'state') == 'normal'}
    assert set(pages) <= visible, visible
    for page in pages:
        app.nav.buttons[page].invoke()
        app.root.update()
        assert app.page_title.get() == page

    product = next(p for p in app.purchase_product['values'] if p.endswith(' | ' + ITEM))

    def purchase(qty, cost):
        app.navigate('Purchases')
        app.root.update()
        assert app.purchase_save.winfo_ismapped()
        _enter(app.supplier, 'Combined test supplier')
        app.purchase_product.set(product)
        _enter(app.purchase_qty, qty)
        _enter(app.purchase_cost, cost)
        app.purchase_save.invoke()
        assert not app.v74_cart

    purchase(12, 60)
    app.navigate('New Bill')
    app.root.update()
    app.bill_date.set(day)
    app.bill_customer.set('Walk-in')
    app.bill_product.set(product)
    app.selected_product()
    assert '122 Kg' in app.available_stock.get(), app.available_stock.get()
    _enter(app.bill_qty, 2)
    _enter(app.bill_rate, 85)
    app.add_to_cart()
    app.paid_text.set('170')
    invoice = app.create_invoice(open_output=False)
    assert invoice
    assert app.bill_date.get() == date.today().isoformat()
    purchase(3, 64)  # A later cost must not change the margin on a previous bill.
    assert app.con.execute('''SELECT c.unit_cost FROM sale_costs c JOIN invoice_items i
                              ON c.item_id=i.id WHERE i.invoice_id=?''', (invoice,)).fetchall() == [(60,)]
    app.navigate('Profit & Loss')
    app.root.update()
    _enter(app.pl_from, day)
    _enter(app.pl_to, day)
    report = app.refresh_profit_loss()
    assert (report['sales'], report['cogs'], report['profit']) == (170, 120, 50), report
    app.navigate('Dashboard')
    app.root.update()
    app.home.day.set(day)
    app.root.update()
    assert app.home.period == 'Choose date'
    assert app.home.report['sales'] == 170 and app.home.report['profit'] == 50
    assert len(app.home.sales.get_children()) == 1


def _launch(role, folder, day):
    assert folder.name.startswith('asct_tests_') and (folder / 'combined-test').is_file()
    assert folder == Path(os.environ['LOCALAPPDATA']).resolve()
    import tkinter.messagebox as dialogs

    def unexpected(*args, **kwargs):
        raise AssertionError(args)

    dialogs.showinfo = dialogs.showerror = unexpected
    dialogs.askyesno = lambda *a, **kw: True
    dialogs.askyesnocancel = lambda *a, **kw: False
    dialogs.showwarning = lambda *a, **kw: None
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import AS_Coconut_Traders_Billing as app
    dialogs.showinfo = lambda *a, **kw: None
    failures = []
    app.root.report_callback_exception = lambda *args: failures.extend(traceback.format_exception(*args))
    try:
        assert app.ROLE == role and app.DB.resolve().is_relative_to(folder)
        if role == 'all':
            _combined(app, day)
        else:
            assert 'Purchases' not in app.nav.buttons
        app.navigate('Payments & History')
        app.root.update()
        tree = app.history_tree
        matches = [row for row in tree.get_children() if tree.set(row, 'Date').startswith(day)]
        assert len(matches) == 1 and tree.set(matches[0], 'Total') == app.money(170)
        assert app.con.execute('SELECT stock,cost FROM products WHERE name=?', (ITEM,)).fetchone() == (123, 64)
        assert not failures, failures
    finally:
        if role == 'all':
            app.home.close()
        app.root.destroy()
        app.con.close()
        app.role_lock.release()


def test_combined():
    from asct_overview import read_overview
    folder = Path(os.environ['LOCALAPPDATA']).resolve()
    assert folder.name.startswith('asct_tests_') and DB.resolve().is_relative_to(folder)
    (folder / 'combined-test').touch()
    script = Path(__file__).resolve().parent / 'tests' / 'combined_workflow.py'
    day = (date.today() - timedelta(days=2)).isoformat()
    for role in ('all', 'sales'):
        result = subprocess.run([sys.executable, str(script), role, str(folder), day],
                                env=dict(os.environ, ASCT_ROLE=role), timeout=45,
                                capture_output=True, encoding='utf-8')
        assert result.returncode == 0, result.stdout + result.stderr
    report = read_overview(DB, day, day)
    equal((report['sales'], report['cogs'], report['profit'], report['estimated']), (170, 120, 50, False))
    equal(stock(ITEM), 123)
    test_sqlite_integrity()


if __name__ == '__main__':
    _launch(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
elif __name__ == 'test_app':
    check('all_in_one_reopens_in_sales', test_combined)
