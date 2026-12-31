"""Disposable saved-bill checks. Never launch a PDF viewer, printer or chat."""
from io import BytesIO
from unittest.mock import patch

from PIL import Image, ImageChops
from pypdf import PdfReader
from asct_printer import PrinterUnavailable


PAPER_MM = {'A6': (105, 148), 'A5': (148, 210)}


def receipt_pages(path, paper):
    pages = list(PdfReader(BytesIO(path.read_bytes())).pages)
    assert pages, path
    width, height = PAPER_MM[paper]
    for page in pages:
        assert abs(float(page.mediabox.width) / mm - width) < .01, page.mediabox
        assert abs(float(page.mediabox.height) / mm - height) < .01, page.mediabox
    return pages


def sample_page(path, paper):
    pages = receipt_pages(path, paper)
    equal(len(pages), 1)
    return pages[0]


def test_print_preview():
    archive = pdf_location(test_iid)
    original = archive.read_bytes()
    colour = sample_page(archive, 'A6')
    opened = []
    with patch.object(tempfile, 'gettempdir', return_value=str(DATA)), \
            patch.dict(globals(), open_pdf=opened.append):
        preview_print_pdf(test_iid)
        image_path = whatsapp_bill_image(test_iid)
    equal(len(opened), 1)
    assert archive != opened[0]
    preview = sample_page(opened[0], 'A6')
    equal(preview.extract_text(), colour.extract_text())
    equal(preview.mediabox, colour.mediabox)
    equal(archive.read_bytes(), original)
    for value in ('Sample Customer', 'Packing Bag', '24,250.00', '19,250.00', 'Thank you'):
        assert value.lower() in preview.extract_text().lower(), value
    assert colour.images and preview.images
    red, green, blue = preview.images[0].image.convert('RGB').split()
    assert not ImageChops.difference(red, green).getbbox()
    assert not ImageChops.difference(red, blue).getbbox()
    with Image.open(image_path) as png:
        assert abs(png.width - float(preview.mediabox.width) * 4) <= 1
        assert abs(png.height - float(preview.mediabox.height) * 4) <= 1
        bounds = ImageChops.difference(png.convert('RGB'), Image.new('RGB', png.size, 'white')).getbbox()
        assert bounds, 'Blank WhatsApp bill'
        assert min(bounds[0], bounds[1], png.width - bounds[2], png.height - bounds[3]) >= 3*mm*4


def test_print_options():
    # Isolate UI language from output language. A cached PDF from another
    # choice must never be silently reused, overwritten or submitted again.
    equal((billing_options.paper, billing_options.bill_language), ('A6', 'en'))
    number = receipt_data(test_iid)['number']
    before = list(con.iterdump())
    archived = {}
    for paper in PAPER_MM:
        for language in ('en', 'ta'):
            opened = []
            with patch.object(billing_options, 'paper', paper), \
                    patch.object(billing_options, 'bill_language', language), \
                    patch.object(billing_options, 'app_language', 'ta' if language == 'en' else 'en'), \
                    patch.object(tempfile, 'gettempdir', return_value=str(DATA)), \
                    patch.dict(globals(), open_pdf=opened.append):
                open_old_bill_pdf(test_iid)
                equal(len(opened), 1)
                path = save_invoice_pdf(test_iid)
                equal(opened[0], path)
                assert path not in archived
                archived[path] = path.read_bytes()
                saved = sample_page(path, paper)
                printed = sample_page(print_copy_pdf(test_iid), paper)
                text = saved.extract_text()
                equal(printed.extract_text(), text)
                for value in (number, '24,250.00', '19,250.00', '5,000.00'):
                    assert value in text, (paper, language, value, text)
                if language == 'en':
                    assert 'thank you' in text.lower()
                    english_images = len(saved.images)
                else:
                    assert 'thank you' not in text.lower()
                    # Tamil glyphs are shaped and embedded in addition to the logo.
                    assert len(saved.images) > english_images
                    image = premium_bill_image(test_iid)
                    assert abs(image.width - float(saved.mediabox.width) * 4) <= 1
                    assert abs(image.height - float(saved.mediabox.height) * 4) <= 1
    for path, content in archived.items():
        equal(path.read_bytes(), content)
    equal(list(con.iterdump()), before)


def test_receipt_wrap_and_gst():
    token = 'UNBROKENCODE' * 10
    con.execute('SAVEPOINT receipt')
    try:
        con.execute("UPDATE customers SET name=?,address=?", (token, 'Customer Road ' * 20))
        con.execute("INSERT OR REPLACE INTO business_settings VALUES('gstin','TEST-GSTIN')")
        con.execute("UPDATE invoice_items SET tax_rate=5,line_total=17062.50 WHERE description='Black Coconut'")
        con.execute("UPDATE invoices SET tax_total=812.50,total=25062.50 WHERE id=?", (test_iid,))
        dest = DATA/'long.pdf'
        receipt_pdf_render(test_iid, dest)
        pages = receipt_pages(dest, 'A6')
        text = '\n'.join(page.extract_text() for page in pages)
        assert token in ''.join(text.split()), text
        for value in ('TEST-GSTIN', '5%', 'GST', '812.50', '25,062.50', 'Thank you'):
            assert value.lower() in text.lower(), text
        image = premium_bill_image(test_iid)
        assert abs(image.height - float(pages[0].mediabox.height) * 4 * len(pages)) <= len(pages)
    finally:
        con.execute('ROLLBACK TO receipt')
        con.execute('RELEASE receipt')


def test_print_routing():
    # Always replace the driver, including on the Windows CI runner.
    opened, jobs = [], []
    def spool(pages, paper, title, *, colour):
        assert colour is False
        jobs.append((paper, title, [page.size for page in pages]))
        return 42

    with patch.object(billing_options, 'paper', 'A5'), \
            patch.object(billing_options, 'bill_language', 'ta'), \
            patch.object(tempfile, 'gettempdir', return_value=str(DATA)), \
            patch.dict(globals(), open_pdf=opened.append), \
            patch.object(os, 'startfile', create=True, side_effect=AssertionError('Unexpected shell print')), \
            patch('asct_printer.print_pages', side_effect=spool) as printer:
        archive = existing_or_rebuilt_pdf(test_iid)
        print_pdf(archive, test_iid)
        equal(len(jobs), 1)
        paper, title, sizes = jobs[0]
        equal(paper, 'A5')
        assert receipt_data(test_iid)['number'] in title
        equal(len(sizes), 1)
        for actual, expected in zip(sizes[0], PAPER_MM[paper]):
            assert abs(actual - expected * mm * 4) <= 1
        equal(opened, [])

        printer.side_effect = PrinterUnavailable('A5 unavailable')
        print_pdf(archive, test_iid)
        equal(len(opened), 1)
        preview = sample_page(opened[0], 'A5')
        assert '19,250.00' in preview.extract_text()
        assert 'thank you' not in preview.extract_text().lower()

        # A job may already have started. Do not retry or offer a duplicate.
        printer.side_effect = OSError('Spooler failed after submission')
        try:
            print_pdf(archive, test_iid)
        except OSError:
            pass
        else:
            raise AssertionError('Printer failure was swallowed')
        equal(printer.call_count, 3)
        equal(len(opened), 1)


def test_fixed_page_overflow():
    # Exercise the real join and page layout without consuming shop stock.
    con.execute('SAVEPOINT overflow')
    try:
        con.execute("UPDATE customers SET name=?,address=?", ('மாதிரி கடை', 'தென்காசி'))
        codes = [f'Pack-{i:03d}' for i in range(45)]
        con.executemany("""INSERT INTO invoice_items(invoice_id,product_id,description,qty,rate,tax_rate,line_total)
                           VALUES(?,?,?,1,1,0,1)""",
                        [(test_iid, pid('Packing Bag'), code) for code in codes])
        con.execute("UPDATE invoices SET subtotal=subtotal+45,total=total+45 WHERE id=?", (test_iid,))
        for paper, language in [('A6', 'en'), ('A5', 'ta')]:
            dest = DATA / f'overflow-{paper}.pdf'
            with patch.object(billing_options, 'paper', paper), \
                    patch.object(billing_options, 'bill_language', language):
                receipt_pdf_render(test_iid, dest)
            pages = receipt_pages(dest, paper)
            assert len(pages) > 1
            text = '\n'.join(page.extract_text() for page in pages)
            assert all(text.count(code) == 1 for code in codes), text
            for total in ('24,295.00', '19,295.00'):
                equal(text.count(total), 1)
                assert total in pages[-1].extract_text()
            if language == 'en':
                equal(text.lower().count('bill total'), 1)
    finally:
        con.execute('ROLLBACK TO overflow')
        con.execute('RELEASE overflow')


def test_receipt_payments():
    con.execute('SAVEPOINT receipt')
    try:
        number, cid = con.execute('SELECT number,customer_id FROM invoices WHERE id=?', (test_iid,)).fetchone()
        con.execute("UPDATE payments SET created='2030-02-01T12:00:00' WHERE invoice_id=?", (test_iid,))
        con.execute("UPDATE invoices SET created='2030-01-01T12:00:00',opening_due=300 WHERE id=?", (test_iid,))
        amounts = receipt_data(test_iid)['amounts']
        equal(amounts, [('Bill total', 24250), ('Previous pending', 300),
                        ('Later receipts', -5000), ('Pending to pay', 19550)])
        con.execute("UPDATE invoices SET opening_due=0,opening_advance=300,paid=total WHERE id=?", (test_iid,))
        con.execute("UPDATE payments SET created='2030-01-01T12:00:00',amount=24250,method='Cash' WHERE invoice_id=?", (test_iid,))
        con.execute("""INSERT INTO customer_payments(customer_id,created,amount,method,reference)
                       VALUES(?,'2030-01-01T12:00:00',100,'Cash',?)""", (cid, 'Advance received with '+number))
        equal(receipt_data(test_iid)['amounts'], [('Bill total', 24250), ('Previous advance', -300),
                                                 ('Paid now (Cash)', -24350), ('Available advance', 400)])
    finally:
        con.execute('ROLLBACK TO receipt')
        con.execute('RELEASE receipt')


check('fixed_size_preview_and_whatsapp_png', test_print_preview)
check('language_and_paper_specific_reprints', test_print_options)
check('print_routing_and_fallback', test_print_routing)
check('receipt_wrap_and_gst', test_receipt_wrap_and_gst)
check('fixed_page_overflow', test_fixed_page_overflow)
check('receipt_payment_timing_and_advance', test_receipt_payments)


def test_archive_variants():
    # Restoring must include variants besides the language currently selected.
    paths=[]
    for paper in PAPER_MM:
        for lang in ('ta','en'):
            with patch.object(billing_options,'paper',paper),patch.object(billing_options,'bill_language',lang):
                paths.append(save_invoice_pdf(test_iid))
    original={p:p.read_bytes() for p in paths}
    recycle_invoice(test_iid)
    assert not any(p.exists() for p in paths)
    restore_invoice(test_iid)
    for p in paths:equal(p.read_bytes(),original[p])


check('recycle_restore_all_bill_variants',test_archive_variants)


def test_print_colour_choices():
    """Check both physical job bitmaps and the manual PDF path without touching a device."""
    navigate('New Bill')
    root.update()
    before = list(con.iterdump())
    jobs, opened = [], []
    def chromatic(image):
        r, g, b = image.convert('RGB').split()
        return bool(ImageChops.difference(r, g).getbbox() or ImageChops.difference(r, b).getbbox())

    def spool(pages, paper, title, *, colour):
        jobs.append((paper, colour, [chromatic(page) for page in pages]))
        return 11

    with patch.object(tempfile, 'gettempdir', return_value=str(DATA)), \
            patch.dict(globals(), open_pdf=opened.append), \
            patch('asct_printer.print_pages') as driver:
        for paper, language in [('A5', 'ta'), ('A6', 'en')]:
            billing_options.save('en', language, paper)
            archive = existing_or_rebuilt_pdf(test_iid)
            original = archive.read_bytes()
            for wanted, button in [(True, colour_btn), (False, mono_btn)]:
                button.invoke()
                equal(BillingOptions(DATA).print_colour, wanted)
                equal(button.kind, 'primary')
                driver.side_effect = spool
                print_pdf(archive, test_iid)
                equal(jobs.pop(), (paper, wanted, [wanted]))
                assert not opened
                driver.side_effect = PrinterUnavailable('Mode unavailable')
                print_pdf(archive, test_iid)
                path = opened.pop()
                assert ('_Colour_' if wanted else '_BW_') in path.name
                print_page = sample_page(path, paper)
                equal(any(chromatic(img.image) for img in print_page.images), wanted)
                equal(archive.read_bytes(), original)
        equal(driver.call_count, 8)
    equal(list(con.iterdump()), before)


check('colour_and_bw_windows_jobs_and_pdf_fallback', test_print_colour_choices)
