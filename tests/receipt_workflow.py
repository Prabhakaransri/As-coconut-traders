"""Runs inside RUN_AUTOMATED_TESTS.py after the sample sale, never sends or prints."""
from io import BytesIO
from unittest.mock import patch

from PIL import Image, ImageChops
from pypdf import PdfReader


def receipt_page(path):
    doc = PdfReader(BytesIO(path.read_bytes()))
    equal(len(doc.pages), 1)
    page = doc.pages[0]
    assert abs(float(page.mediabox.width) / mm - 80) < .01
    return page


def test_thermal_preview():
    archive = pdf_location(test_iid)
    original = archive.read_bytes()
    colour = receipt_page(archive)
    opened = []
    with patch.object(tempfile, 'gettempdir', return_value=str(DATA)), \
            patch.dict(globals(), open_pdf=opened.append):
        preview_thermal_pdf(test_iid)
        image_path = whatsapp_bill_image(test_iid)
    equal(len(opened), 1)
    thermal = receipt_page(opened[0])
    equal(thermal.extract_text(), colour.extract_text())
    equal(thermal.mediabox, colour.mediabox)
    equal(archive.read_bytes(), original)
    for value in ('Sample Customer', 'Packing Bag', '24,250.00', '19,250.00', 'Thank you'):
        assert value in thermal.extract_text(), value
    assert colour.images and thermal.images
    assert thermal.images[0].image.mode == 'L'
    with Image.open(image_path) as png:
        assert abs(png.height - float(thermal.mediabox.height) * 4) <= 1
        bounds = ImageChops.difference(png, Image.new('RGB', png.size, 'white')).getbbox()
        assert bounds[0] >= 4*mm*4 and png.width - bounds[2] >= 4*mm*4
        assert 0 < png.height - bounds[3] < 6*mm*4


def test_receipt_wrap_and_gst():
    original = receipt_page(pdf_location(test_iid))
    token = 'UNBROKENCODE' * 10
    lines = _receipt_wrap(token, 12, len)
    equal(''.join(lines), token)
    assert max(map(len, lines)) <= 12
    con.execute('SAVEPOINT receipt')
    try:
        con.execute("UPDATE customers SET name=?,address=?", (token, 'Customer Road ' * 20))
        con.execute("INSERT OR REPLACE INTO business_settings VALUES('gstin','TEST-GSTIN')")
        con.execute("UPDATE invoice_items SET tax_rate=5,line_total=17062.50 WHERE description='Black Coconut'")
        con.execute("UPDATE invoices SET tax_total=812.50,total=25062.50 WHERE id=?", (test_iid,))
        dest = DATA/'long.pdf'
        receipt_pdf_render(test_iid, dest)
        page = receipt_page(dest)
        text = page.extract_text()
        assert token in ''.join(text.split())
        for value in ('TEST-GSTIN', '5% GST', '812.50', '25,062.50', 'Thank you'):
            assert value in text, text
        assert page.mediabox.height > original.mediabox.height
        image = premium_bill_image(test_iid)
        assert abs(image.height - float(page.mediabox.height) * 4) <= 1
    finally:
        con.execute('ROLLBACK TO receipt')
        con.execute('RELEASE receipt')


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


check('thermal_preview_and_whatsapp_png', test_thermal_preview)
check('receipt_wrap_and_gst', test_receipt_wrap_and_gst)
check('receipt_payment_timing_and_advance', test_receipt_payments)
