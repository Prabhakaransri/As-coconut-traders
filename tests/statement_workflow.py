"""Export disposable customer statements without opening an external PDF viewer."""
from io import BytesIO
from unittest.mock import patch
from pypdf import PdfReader


def statement_pages(paper, language):
    with patch.object(billing_options, 'paper', paper), \
            patch.object(billing_options, 'bill_language', language), \
            patch.object(billing_options, 'app_language', 'en' if language == 'ta' else 'ta'), \
            patch.dict(globals(), open_pdf=lambda path: None):
        path = save_statement_pdf()
        assert path and billing_options.suffix in path.stem, errors
    pages = list(PdfReader(BytesIO(path.read_bytes())).pages)
    dim = {'A5': (148, 210), 'A6': (105, 148)}[paper]
    for page in pages:
        assert abs(float(page.mediabox.width)/mm - dim[0]) < .01
        assert abs(float(page.mediabox.height)/mm - dim[1]) < .01
    return pages


def test_statement_languages():
    ledger_customer.set('1 | Sample Customer')
    ledger_period.set('All Time')
    before = list(con.iterdump())
    for paper, lang in [('A6', 'en'), ('A5', 'ta')]:
        pages = statement_pages(paper, lang)
        equal(len(pages), 1)
        text = pages[0].extract_text()
        for value in ('Sample Customer', '0000000000', '24,250.00', '24,750.00', '-500.00'):
            assert value in text, text
        equal('Closing balance' in text, lang == 'en')
        if lang == 'ta':
            assert len(pages[0].images) > 1
    equal(list(con.iterdump()), before)


def test_empty_and_multipage_statement():
    ledger_period.set('Custom Dates')
    setentry(ledger_from, '2098-01-01')
    setentry(ledger_to, '2098-01-31')
    empty = statement_pages('A6', 'en')[0].extract_text()
    assert 'No transactions' in empty
    equal(empty.count('-500.00'), 2)
    con.execute('SAVEPOINT long_statement')
    try:
        refs = [f'Deposit-{i:03d}' for i in range(35)]
        con.executemany("""INSERT INTO customer_payments(customer_id,created,amount,method,reference)
                           VALUES(1,'2098-01-09T08:00:00',1.25,'Cash',?)""", [(v,) for v in refs])
        before = list(con.iterdump())
        pages = statement_pages('A6', 'ta')
        assert len(pages) > 1
        text = '\n'.join(page.extract_text() for page in pages)
        assert all(text.count(value) == 1 for value in refs)
        assert '-543.75' in pages[-1].extract_text()
        assert '₹43.75' in pages[-1].extract_text()
        equal(list(con.iterdump()), before)
    finally:
        con.execute('ROLLBACK TO long_statement')
        con.execute('RELEASE long_statement')


def test_statement_openings():
    def verify(totals, count, language):
        before = list(con.iterdump())
        text = '\n'.join(page.extract_text() for page in statement_pages('A6', language))
        equal(ledger_summary._totals, totals)
        equal(len(ledger_tree.get_children()), count)
        path = DATA / 'statement-openings.csv'
        with patch.object(filedialog, 'asksaveasfilename', return_value=str(path)):
            export_ledger_csv()
        with path.open(encoding='utf-8-sig', newline='') as stream:
            exported = list(csv.reader(stream))
        equal(len(exported[3:]), count)
        for amount in totals:
            assert money(amount) in text, text
            assert money(amount) in exported[1][1], exported
        if count:
            equal(exported[-1][-1], money(totals[-1]))
        equal(list(con.iterdump()), before)

    con.execute('SAVEPOINT opening_statements')
    try:
        for opening in (200.50, -200.50):
            cid = con.execute("INSERT INTO customers(name) VALUES('Opening test')").lastrowid
            con.execute("""INSERT INTO customer_opening_balances(customer_id,amount,updated)
                           VALUES(?,?,datetime('now'))""", (cid, opening))
            ledger_customer.set(f'{cid} | Opening test')
            ledger_period.set('All Time')
            verify((opening, 0, 0, opening), 0, 'en')
            # The invoice's cached paid amount includes a payment received one day later.
            iid = con.execute("""INSERT INTO invoices(number,customer_id,created,subtotal,tax_total,total,paid)
                                 VALUES(?,?,'2025-01-10T11:00:00',120.25,0,120.25,50.25)""",
                              (f'Opening test {cid}', cid)).lastrowid
            con.executemany("INSERT INTO payments(invoice_id,created,amount,method) VALUES(?,?,?,'UPI')",
                            [(iid, '2025-01-10T11:00:00', 20.25), (iid, '2025-01-11T09:00:00', 30)])
            con.execute("""INSERT INTO customer_payments(customer_id,created,amount,method)
                           VALUES(?,'2025-01-12T15:00:00',25.5,'Cash')""", (cid,))
            verify((opening, 120.25, 75.75, opening + 44.50), 4, 'en')
            equal(ledger_summary._totals[-1], customer_balance(cid))
            ledger_period.set('Custom Dates')
            setentry(ledger_from, '2025-01-11')
            setentry(ledger_to, '2025-01-11')
            verify((opening + 100, 0, 30, opening + 70), 1, 'ta')
    finally:
        con.execute('ROLLBACK TO opening_statements')
        con.execute('RELEASE opening_statements')


def test_statement_rename_and_share():
    from urllib.parse import parse_qs, urlsplit

    def draft(language):
        with patch.object(billing_options, 'bill_language', language), \
                patch.object(billing_options, 'app_language', 'en' if language == 'ta' else 'ta'), \
                patch.object(webbrowser, 'open') as opened:
            share_statement_whatsapp()
        opened.assert_called_once()
        url = urlsplit(opened.call_args.args[0])
        equal((url.netloc, url.path), ('wa.me', '/919000000001'))
        return parse_qs(url.query)['text'][0]

    con.execute('SAVEPOINT statement_customer')
    try:
        cid = con.execute("INSERT INTO customers(name,phone) VALUES('A customer','9000000001')").lastrowid
        con.execute("""INSERT INTO customer_opening_balances(customer_id,amount,updated)
                       VALUES(?,-123.45,datetime('now'))""", (cid,))
        ledger_customer.set(f'{cid} | A customer')
        con.execute("UPDATE customers SET name='Z customer' WHERE id=?", (cid,))
        refresh_ledger_customers()
        equal(ledger_customer.get(), f'{cid} | Z customer')
        ledger_period.set('All Time')
        for lang, period, balance in [('en', 'All time', 'Available advance'),
                                      ('ta', 'அனைத்து நாட்களும்', 'கைவசம் உள்ள முன்பணம்')]:
            msg = draft(lang)
            for value in ('Z customer', period, balance, '₹123.45'):
                assert value in msg, msg
            assert '0001-01-01' not in msg and '9999-12-31' not in msg
        ledger_period.set('Custom Dates')
        setentry(ledger_from, '2025-01-01')
        setentry(ledger_to, '2025-01-31')
        assert '2025-01-01 - 2025-01-31' in draft('en')
    finally:
        con.execute('ROLLBACK TO statement_customer')
        con.execute('RELEASE statement_customer')


check('statement_language_and_sizes', test_statement_languages)
check('statement_empty_and_multipage', test_empty_and_multipage_statement)
check('statement_opening_due_and_advance_in_pdf_and_csv', test_statement_openings)
check('statement_renamed_customer_and_localized_share_draft', test_statement_rename_and_share)
