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


check('statement_language_and_sizes', test_statement_languages)
check('statement_empty_and_multipage', test_empty_and_multipage_statement)
