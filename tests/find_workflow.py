"""Exercise the saved-bill search on the isolated shop built by sample_workflow."""


def test_saved_bill_search():
    today = datetime.now().date()

    def day(ago):
        return (today - timedelta(days=ago)).isoformat()

    def shown():
        return [history_tree.set(row, 'Invoice') for row in history_tree.get_children()]

    def summary(count, total, paid):
        equal([label.cget('text') for label in history_finder.amounts],
              [f'{count:,}', money(total), money(paid), money(total-paid)])

    with con:
        cid = con.execute("INSERT INTO customers(name,phone) VALUES('Kaveri தேங்காய்','+91 12345-67890')").lastrowid
        sql = """INSERT INTO invoices(number,customer_id,created,subtotal,tax_total,total,paid,notes)
                 VALUES(?,?,?,100.50,0,100.50,?,'Cash')"""
        con.executemany(sql, [(f'FIND-{n}', cid, day(n)+'T23:59:59', paid)
                              for n, paid in [(7, 100.50), (6, 0), (1, 50.25), (0, 100.50)]])
        con.executemany(sql, ((f'PAST-{i}', None, day(60)+' 00:00:00', 100.50)
                              for i in range(1001)))
    refresh_history()
    equal(len(shown()), 1006)
    summary(1006, 24250 + 100.5 * 1005, 5000 + 100.5 * 1003 + 50.25)
    payment_invoice.current(0)
    setentry(payment_amount, '50')
    before = (payment_invoice.get(), payment_invoice['values'], payment_amount.get())

    for term in ('  kaVERi', 'தேங்காய்', '1234567890', '+91 (12345) 67890', 'find-'):
        history_search.set(term)
        equal(shown(), ['FIND-0', 'FIND-1', 'FIND-6', 'FIND-7'])
        summary(4, 402, 251.25)
    history_finder.date_buttons['Last 7 days'].invoke()
    equal(shown(), ['FIND-0', 'FIND-1', 'FIND-6'])
    history_finder.status_buttons['Unpaid'].invoke()
    equal(shown(), ['FIND-1', 'FIND-6'])
    summary(2, 201, 50.25)
    set_history_period('Today')
    equal(shown(), [])
    summary(0, 0, 0)
    set_history_status('Paid')
    equal(shown(), ['FIND-0'])
    set_history_status('All')
    set_history_period('Yesterday')
    equal(shown(), ['FIND-1'])
    set_history_period('This month')
    equal(shown(), [f'FIND-{n}' for n in (0, 1, 6, 7) if day(n)[:7] == day(0)[:7]])
    calendar = history_finder.date_buttons['Choose date'].invoke()
    calendar.destroy()
    equal(history_finder.period, 'This month')
    history_day.set(day(7))
    equal(shown(), ['FIND-7'])
    summary(1, 100.50, 100.50)
    clear_history_filters()
    equal(history_day.get(), '')
    equal(len(shown()), 1006)
    equal((payment_invoice.get(), payment_invoice['values'], payment_amount.get()), before)
    history_search.set(day(6))
    equal(shown(), ['FIND-6'])
    history_search.set('Sample Customer')
    set_history_status('Unpaid')
    # The existing ledger credit is independent of the original bill balance.
    summary(1, 24250, 5000)
    assert not any('Sample Customer' in entry for entry in payment_invoice['values'])
    history_search.set('FIND-1')
    summary(1, 100.50, 50.25)
    payment_invoice.set(next(entry for entry in payment_invoice['values'] if 'FIND-1' in entry))
    setentry(payment_amount, '50.25')
    receive_payment()
    equal(shown(), [])
    set_history_status('Paid')
    equal(shown(), ['FIND-1'])
    summary(1, 100.50, 100.50)
    test_sqlite_integrity()


def test_search_shortcut():
    navigate('New Bill')
    root.update()
    history_search.set('Kaveri')
    bill_qty.focus_force()
    root.update()
    bill_qty.event_generate('<Control-f>')
    root.update()
    equal(page_title.get(), 'Payments & History')
    equal(root.focus_get(), history_search_entry)
    assert history_search_entry.selection_present()
    clear_history_filters()
    equal(history_search.get(), '')


check('find_paid_unpaid_phone_calendar_totals_and_no_row_limit', test_saved_bill_search)
check('find_bill_from_sales_form', test_search_shortcut)
