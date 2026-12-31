import sqlite3, tkinter as tk, csv, shutil, os, sys, webbrowser, re, json, tempfile, hashlib, secrets
from urllib.parse import quote
from tkinter import ttk, messagebox, filedialog, simpledialog
from datetime import datetime, timedelta
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
# V45 build: logos/banner live next to the script, or in PyInstaller's bundle folder when packaged as an EXE.
BASE_DIR=Path(getattr(sys,'_MEIPASS',None) or Path(__file__).resolve().parent)

from asct_bill import Bill
from asct_customers import Customers, write_opening
from asct_holds import show_held_bills
from asct_date import BillDatePicker, parse_bill_date
from asct_options import BillingOptions
from asct_roles import EditorLocks, LocalLock, launch_role
from asct_owner import OwnerDashboard
from asct_profit import ProfitReport
from asct_tamil import translate
from asct_language import Localizer, Dialogs, ChoiceBox
import asct_printer
from asct_dashboard import Dashboard
from asct_display import Display, enable_native_dpi
from asct_ui import Navigation, Header, Panel, Action, configure, GREEN, BLUE, BG, INK, MUTED, EDGE, WHITE
enable_native_dpi()
ROLE=launch_role(__name__,globals().get('ASCT_ROLE'))
APP={'all':'ASCT All-in-One  |  V82.6','sales':'ASCT Sales  |  V82.6','stock':'ASCT Stock  |  Purchase & Stock  |  V82.6',
     'full':'AS Coconut Traders | Premium Billing V82.6'}[ROLE]
DATA=Path(os.environ.get('LOCALAPPDATA',str(Path.home()))) / 'AS_Coconut_Traders_V72_Fresh_Start'
DATA.mkdir(parents=True,exist_ok=True)
billing_options=BillingOptions(DATA,role=ROLE)
startup_lock=LocalLock(DATA,'startup')
role_lock=EditorLocks(DATA,ROLE)
if ROLE!='full':
    if not role_lock.acquire():
        warning=('Save your work and close Sales and Purchase & Stock before opening All-in-One. If All-in-One is already open, use its taskbar icon.'
                 if ROLE=='all' else 'This editor or All-in-One is already open. To switch, save your work and close the other window first.')
        messagebox.showinfo(APP,translate(warning) if billing_options.app_language=='ta' else warning)
        raise SystemExit(0)
    if not startup_lock.acquire(25):
        messagebox.showerror(APP,'Another app is preparing your data. Please reopen this app in a moment.')
        raise SystemExit(1)

DB=DATA/'billing.db'
con=sqlite3.connect(DB,timeout=10)

def verified_backup(path):
    """Create and verify a separate SQLite snapshot before making it visible."""
    path=Path(path)
    if path.resolve()==DB.resolve() or (path.exists() and path.samefile(DB)):
        raise ValueError('Choose a different file from the live billing database.')
    if con.in_transaction:
        raise RuntimeError('Finish the current transaction before making a backup.')
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,suffix='.tmp',delete=False) as f:
        tmp=Path(f.name)
    try:
        target=sqlite3.connect(tmp)
        try:
            con.backup(target)
            if target.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
                raise ValueError('Backup failed the SQLite integrity check.')
        finally:
            target.close()
        tmp.replace(path)
        return path
    finally:
        tmp.unlink(missing_ok=True)

# Preserve a verified pre-upgrade copy, including installations already on V82.
if DB.stat().st_size and con.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('stock_postings','sale_costs','held_bills')").fetchone()[0]<3:
    try:
        verified_backup(DATA/'Backups'/f'Before_V82_5_{datetime.now():%Y%m%d_%H%M%S_%f}.db')
    except Exception as exc:
        messagebox.showerror('Upgrade paused',f'Could not back up the existing database.\n{exc}')
        con.close()
        raise SystemExit(1)

con.execute('PRAGMA foreign_keys=ON')
con.executescript('''
CREATE TABLE IF NOT EXISTS held_bills(
 id INTEGER PRIMARY KEY AUTOINCREMENT,saved TEXT NOT NULL,customer_id INTEGER REFERENCES customers(id),
 day TEXT NOT NULL,total REAL NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY,name TEXT NOT NULL,phone TEXT,address TEXT,gstin TEXT);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE,unit TEXT NOT NULL DEFAULT 'Nos',stock REAL NOT NULL DEFAULT 0,cost REAL NOT NULL DEFAULT 0,rate REAL NOT NULL DEFAULT 0,hsn TEXT DEFAULT '',tax REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY,number TEXT UNIQUE NOT NULL,customer_id INTEGER,created TEXT NOT NULL,subtotal REAL NOT NULL,tax_total REAL NOT NULL,total REAL NOT NULL,paid REAL NOT NULL DEFAULT 0,notes TEXT,FOREIGN KEY(customer_id) REFERENCES customers(id));
CREATE TABLE IF NOT EXISTS invoice_items(id INTEGER PRIMARY KEY,invoice_id INTEGER NOT NULL,product_id INTEGER,description TEXT NOT NULL,qty REAL NOT NULL,rate REAL NOT NULL,tax_rate REAL NOT NULL,line_total REAL NOT NULL,FOREIGN KEY(invoice_id) REFERENCES invoices(id));
CREATE TABLE IF NOT EXISTS sale_costs(
 item_id INTEGER PRIMARY KEY REFERENCES invoice_items(id) ON DELETE CASCADE,
 unit_cost REAL NOT NULL);
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY,invoice_id INTEGER NOT NULL,created TEXT NOT NULL,amount REAL NOT NULL,method TEXT,FOREIGN KEY(invoice_id) REFERENCES invoices(id));
CREATE TABLE IF NOT EXISTS purchases(id INTEGER PRIMARY KEY,created TEXT NOT NULL,supplier TEXT,product_id INTEGER NOT NULL,qty REAL NOT NULL,unit_cost REAL NOT NULL,amount REAL NOT NULL,FOREIGN KEY(product_id) REFERENCES products(id));
CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY,created TEXT NOT NULL,description TEXT NOT NULL,amount REAL NOT NULL);
''')
con.execute("""CREATE TABLE IF NOT EXISTS business_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
)""")
con.execute("CREATE TABLE IF NOT EXISTS daily_rates(id INTEGER PRIMARY KEY,product_id INTEGER NOT NULL,changed TEXT NOT NULL,rate REAL NOT NULL,FOREIGN KEY(product_id) REFERENCES products(id))")
con.execute("""CREATE TABLE IF NOT EXISTS customer_payments (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    created TEXT NOT NULL,
    amount REAL NOT NULL CHECK(amount > 0),
    method TEXT NOT NULL,
    reference TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(customer_id) REFERENCES customers(id)
)""")
con.execute("""CREATE TABLE IF NOT EXISTS deleted_invoices (
    invoice_id INTEGER PRIMARY KEY,
    invoice_number TEXT NOT NULL,
    customer_name TEXT NOT NULL,
    deleted_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    payload TEXT NOT NULL,
    pdf_original TEXT NOT NULL DEFAULT '',
    pdf_trashed TEXT NOT NULL DEFAULT ''
)""")
con.execute("""CREATE TABLE IF NOT EXISTS stock_adjustments (
    id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL, created TEXT NOT NULL,
    old_stock REAL NOT NULL, new_stock REAL NOT NULL, difference REAL NOT NULL,
    reason TEXT NOT NULL, FOREIGN KEY(product_id) REFERENCES products(id)
)""")
# V35 reversible archive for packing bag purchase/payment history.
con.execute("""CREATE TABLE IF NOT EXISTS bag_history_archive (
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, source_id INTEGER NOT NULL,
 deleted_at TEXT NOT NULL, payload TEXT NOT NULL, restored INTEGER NOT NULL DEFAULT 0
)""")
con.commit()
# V37: Preserve any pre-existing archived invoice when SQLite IDs were reused.
# Keep conflicting records in a separate audit table; never silently discard them.
con.execute("""CREATE TABLE IF NOT EXISTS archived_invoice_conflicts (
 id INTEGER PRIMARY KEY, original_invoice_id INTEGER NOT NULL,
 invoice_number TEXT NOT NULL, customer_name TEXT NOT NULL,
 deleted_at TEXT NOT NULL, expires_at TEXT NOT NULL,
 payload TEXT NOT NULL, pdf_original TEXT NOT NULL, pdf_trashed TEXT NOT NULL,
 moved_at TEXT NOT NULL
)""")
con.commit()
# V14: retain existing records; add an active flag without changing invoice history.
_product_columns = {r[1] for r in con.execute('PRAGMA table_info(products)')}
if 'active' not in _product_columns:
    con.execute('ALTER TABLE products ADD COLUMN active INTEGER NOT NULL DEFAULT 1')
# V33 CLEAN START: exactly 14 selectable coconut products, in fixed serial order.
# The original 11 categories include Mature Coconut; it is replaced by four
# distinct variants, making 14 sellable coconut products (11 - 1 + 4).
MATURE_TYPES = [
    ('Black Coconut','Kg'), ('Small Size Coconut','Kg'),
    ('Big Size Coconut','Kg'), ('Pollachi Coconut','Kg')
]
PRODUCT_CATALOG = [
    ('Fresh Coconut','Nos'),
    *MATURE_TYPES,
    ('Tender Coconut','Nos'), ('Coconut Oil','Litre'),
    ('Coconut Water','Litre'), ('Coconut Copra','Kg'),
    ('Desiccated Coconut','Kg'), ('Coconut Husk (Coir Fibre)','Kg'),
    ('Coir Pith (Coco Peat)','Kg'), ('Coconut Shell','Kg'),
    ('Coconut Charcoal','Kg')
]
for _name, _unit in PRODUCT_CATALOG:
    con.execute('INSERT OR IGNORE INTO products(name,unit,stock,cost,rate,hsn,tax,active) VALUES(?,?,0,0,0,"",0,1)', (_name,_unit))
# Keep the original fourteen coconut serials and use one bag ID across all screens.
STOCK_CATALOG=PRODUCT_CATALOG+[('Packing Bag','Nos')]
con.execute("INSERT OR IGNORE INTO products(name,unit,stock,cost,rate,hsn,tax,active) VALUES('Packing Bag','Nos',0,0,0,'',0,1)")
# V15 supplier purchase ledger: existing purchases remain intact.
con.execute("""CREATE TABLE IF NOT EXISTS supplier_payments (
 id INTEGER PRIMARY KEY, supplier TEXT NOT NULL, created TEXT NOT NULL,
 amount REAL NOT NULL CHECK(amount>0), method TEXT NOT NULL DEFAULT 'Cash', reference TEXT NOT NULL DEFAULT ''
)""")
_purchase_columns={r[1] for r in con.execute('PRAGMA table_info(purchases)')}
if 'paid' not in _purchase_columns:
    con.execute('ALTER TABLE purchases ADD COLUMN paid REAL NOT NULL DEFAULT 0')
con.execute('''CREATE TABLE IF NOT EXISTS supplier_change_audit (
 id INTEGER PRIMARY KEY, created TEXT NOT NULL, kind TEXT NOT NULL,
 source_id INTEGER NOT NULL, action TEXT NOT NULL, before_json TEXT NOT NULL,
 after_json TEXT NOT NULL DEFAULT '', backup_path TEXT NOT NULL DEFAULT ''
)''')
con.commit()
con.commit()
con.execute('''CREATE TABLE IF NOT EXISTS purchase_groups (
 id INTEGER PRIMARY KEY, supplier TEXT NOT NULL, created TEXT NOT NULL,
 note TEXT NOT NULL DEFAULT ''
)''')
if 'group_id' not in {r[1] for r in con.execute('PRAGMA table_info(purchases)')}:
    con.execute('ALTER TABLE purchases ADD COLUMN group_id INTEGER REFERENCES purchase_groups(id)')
con.execute('CREATE INDEX IF NOT EXISTS idx_purchases_group ON purchases(group_id)')
con.commit()
con.execute("""CREATE TABLE IF NOT EXISTS invoice_sequence (
    id INTEGER PRIMARY KEY CHECK(id=1), last_number INTEGER NOT NULL
)""")
con.execute('INSERT OR IGNORE INTO invoice_sequence(id,last_number) VALUES(1,0)')
con.commit()
# V43: audit every actual stock balance change, including purchases, sales,
# corrections, invoice deletion/restoration and bag purchase deletion/restoration.
# Baseline is captured once when upgrading, so existing stock is carried forward.
con.execute("""CREATE TABLE IF NOT EXISTS stock_movement_log (
 id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL,
 changed TEXT NOT NULL, old_stock REAL NOT NULL, new_stock REAL NOT NULL,
 qty_in REAL NOT NULL, qty_out REAL NOT NULL,
 FOREIGN KEY(product_id) REFERENCES products(id))""")
con.execute("""CREATE TABLE IF NOT EXISTS stock_register_baseline (
 product_id INTEGER PRIMARY KEY, initial_qty REAL NOT NULL,
 started TEXT NOT NULL, FOREIGN KEY(product_id) REFERENCES products(id))""")
con.execute("""INSERT OR IGNORE INTO stock_register_baseline(product_id,initial_qty,started)
 SELECT id,stock,datetime('now','localtime') FROM products""")
con.execute("""CREATE TRIGGER IF NOT EXISTS v43_log_stock_changes
 AFTER UPDATE OF stock ON products
 WHEN ABS(NEW.stock-OLD.stock)>0.0000001
 BEGIN
 INSERT INTO stock_movement_log(product_id,changed,old_stock,new_stock,qty_in,qty_out)
 VALUES(NEW.id,strftime('%Y-%m-%dT%H:%M:%S','now','localtime'),OLD.stock,NEW.stock,
 CASE WHEN NEW.stock>OLD.stock THEN NEW.stock-OLD.stock ELSE 0 END,
 CASE WHEN NEW.stock<OLD.stock THEN OLD.stock-NEW.stock ELSE 0 END);
 END""")
# Keep the original stock audit intact. A posting ties a specific movement to
# its source and carries its current register quantity. A zero posting is an
# audited void/correction. Unattributed legacy movements remain visible.
con.executescript("""
CREATE INDEX IF NOT EXISTS stock_movement_product ON stock_movement_log(product_id,id);
CREATE TABLE IF NOT EXISTS stock_postings(
 movement_id INTEGER PRIMARY KEY REFERENCES stock_movement_log(id),
 kind TEXT NOT NULL CHECK(kind IN ('purchase','sale')),
 source_id INTEGER NOT NULL, day TEXT NOT NULL, quantity REAL NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS stock_live_source ON stock_postings(kind,source_id)
 WHERE quantity<>0;
CREATE TABLE IF NOT EXISTS stock_reset_cutoffs(
 reset_id INTEGER PRIMARY KEY, last_movement INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS rev1_bag_stock_links(
 purchase_id INTEGER PRIMARY KEY, movement_id INTEGER NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS rev1_voided_stock_movements(
 movement_id INTEGER PRIMARY KEY, archive_id INTEGER NOT NULL);
CREATE VIEW IF NOT EXISTS stock_register_movements AS
 SELECT m.id,m.product_id,m.changed,COALESCE(p.day,substr(m.changed,1,10)) AS day,
        COALESCE(MAX(p.quantity,0),m.qty_in) AS qty_in,
        COALESCE(MAX(-p.quantity,0),m.qty_out) AS qty_out
 FROM stock_movement_log m
 LEFT JOIN stock_postings p ON p.movement_id=m.id
 LEFT JOIN rev1_voided_stock_movements v ON v.movement_id=m.id
 WHERE v.movement_id IS NULL AND (p.quantity IS NULL OR p.quantity<>0);
""")
# Import only exact Rev-1 links. Matching amounts alone cannot identify a trade.
con.execute("""INSERT OR IGNORE INTO stock_postings
 SELECT m.id,'purchase',p.id,substr(m.changed,1,10),p.qty
 FROM rev1_bag_stock_links l JOIN purchases p ON p.id=l.purchase_id
 JOIN products pr ON pr.id=p.product_id AND pr.name='Packing Bag'
 JOIN stock_movement_log m ON m.id=l.movement_id AND m.product_id=p.product_id
 WHERE ABS(m.qty_in-p.qty)<0.0000001
 AND NOT EXISTS (SELECT 1 FROM rev1_voided_stock_movements WHERE movement_id=m.id)""")
con.commit()

def change_stock(product_id, delta):
    """Apply one change inside the caller's transaction and return its audit ID."""
    before=con.execute('SELECT COALESCE(MAX(id),0) FROM stock_movement_log').fetchone()[0]
    updated=con.execute('''UPDATE products SET stock=MAX(0,stock+?)
        WHERE id=? AND stock+?>=-0.00000001''',(delta,product_id,delta))
    if not updated.rowcount:
        name=con.execute('SELECT name FROM products WHERE id=?',(product_id,)).fetchone()
        raise ValueError('Insufficient stock for '+name[0] if name else 'Product no longer available')
    movement=con.execute('SELECT id FROM stock_movement_log WHERE id>? AND product_id=?',
                         (before,product_id)).fetchone()
    if not movement:raise ValueError('Stock quantity is too small to record.')
    return movement[0]

def stock_cutoff(product_id,day):
    # Older reset records have just a timestamp. New resets also identify
    # the last raw movement, so two actions in the same second stay distinct.
    return con.execute('''SELECT c.last_movement,REPLACE(r.created,' ','T')
        FROM bulk_product_resets r JOIN bulk_product_reset_items i ON i.reset_id=r.id
        LEFT JOIN stock_reset_cutoffs c ON c.reset_id=r.id
        WHERE i.product_id=? AND substr(r.created,1,10)<=?
        ORDER BY r.created DESC,r.id DESC LIMIT 1''',(product_id,day)).fetchone() or (0,'')

def post_stock(kind,source_id,product_id,quantity,created):
    movement=change_stock(product_id,quantity)
    today=datetime.now().date().isoformat()
    _,cutoff=stock_cutoff(product_id,today)
    day=created[:10] if created[:10]>=cutoff[:10] else today
    con.execute('INSERT INTO stock_postings VALUES(?,?,?,?,?)',
                (movement,kind,source_id,day,quantity))

def post_sale_stock(item_id,product_id,quantity,created):
    if quantity<=0:raise ValueError('Sale quantity must be positive')
    post_stock('sale',item_id,product_id,-quantity,created)

def check_bag_count(name,qty):
    if name=='Packing Bag' and not float(qty).is_integer():
        raise ValueError('Enter a whole number of bags.')

def post_purchase_stock(purchase_id):
    product_id,qty,cost,created,name=con.execute(
        '''SELECT p.product_id,p.qty,p.unit_cost,p.created,pr.name FROM purchases p
           JOIN products pr ON pr.id=p.product_id WHERE p.id=?''',(purchase_id,)).fetchone()
    check_bag_count(name,qty)
    if qty<=0:raise ValueError('Quantity must be positive')
    post_stock('purchase',purchase_id,product_id,qty,created)
    con.execute('UPDATE products SET cost=? WHERE id=?',(cost,product_id))

def revise_stock(kind,source_id,product_id,old_qty,new_qty=0,created=None):
    """Correct the original register entry, keeping both physical audit events."""
    link=con.execute('''SELECT p.movement_id,p.day,m.changed FROM stock_postings p
        JOIN stock_movement_log m ON m.id=p.movement_id
        WHERE p.kind=? AND p.source_id=? AND p.quantity<>0 AND m.product_id=?
        AND ABS(p.quantity-?)<0.0000001''',(kind,source_id,product_id,old_qty)).fetchone()
    delta=new_qty-old_qty
    correction=change_stock(product_id,delta) if delta else None
    if not link:
        # Older releases did not link all transactions. Preserve those raw
        # adjustments rather than accidentally hiding a different transaction.
        return
    day=created[:10] if created else link[1]
    cutoff_id,cutoff=stock_cutoff(product_id,datetime.now().date().isoformat())
    prior_epoch=link[0]<=cutoff_id if cutoff_id is not None else link[2].replace(' ','T')<=cutoff
    if not prior_epoch and day<cutoff[:10]:raise ValueError('Purchase date precedes the latest stock reset.')
    con.execute('UPDATE stock_postings SET quantity=?,day=? WHERE movement_id=?',
                (new_qty,day,link[0]))
    # Corrections across a reset must remain visible in the new epoch.
    if correction and not prior_epoch:
        con.execute('INSERT INTO stock_postings VALUES(?,?,?,?,0)',(correction,kind,source_id,day))

def revise_purchase_stock(before,after=None):
    purchase_id,_,_,product_id,qty=before[:5]
    if after:
        product=con.execute('SELECT name FROM products WHERE id=?',(after[3],)).fetchone()
        if not product:raise ValueError('The selected product no longer exists.')
        check_bag_count(product[0],after[4])
    if after and after[3]==product_id:
        revise_stock('purchase',purchase_id,product_id,qty,after[4],after[1])
    else:
        revise_stock('purchase',purchase_id,product_id,qty)
        if after:post_stock('purchase',purchase_id,after[3],after[4],after[1])
    con.execute('DELETE FROM rev1_bag_stock_links WHERE purchase_id=?',(purchase_id,))

# V44: Preserve the customer account position at bill creation for historical PDFs.
_invoice_cols={r[1] for r in con.execute('PRAGMA table_info(invoices)')}
for _column in ('opening_due','opening_advance'):
    if _column not in _invoice_cols:
        con.execute(f'ALTER TABLE invoices ADD COLUMN {_column} REAL NOT NULL DEFAULT 0')
con.commit()

con.execute("""CREATE TABLE IF NOT EXISTS customer_opening_balances(
 customer_id INTEGER PRIMARY KEY, amount REAL NOT NULL, updated TEXT NOT NULL)""")
con.execute("""CREATE TABLE IF NOT EXISTS customer_opening_audit(
 id INTEGER PRIMARY KEY,customer_id INTEGER,old_amount REAL,new_amount REAL,
 changed TEXT,backup_path TEXT)""")
con.commit()
def opening_amount(cid):
    if not cid:return 0.
    r=con.execute('SELECT amount FROM customer_opening_balances WHERE customer_id=?',(cid,)).fetchone()
    return float(r[0]) if r else 0.
def customer_account_position(customer_id,through=None):
    if not customer_id:return (0.0,0.0)
    if through:
        # An old invoice's cached paid total can include later collections. Use
        # the same dated receipts as the customer ledger and closing report.
        due,deposits=con.execute('''SELECT
            (SELECT COALESCE(SUM(total),0) FROM invoices
             WHERE customer_id=:cid AND REPLACE(created,' ','T')<=:stamp),
            (SELECT COALESCE(SUM(p.amount),0) FROM payments p JOIN invoices i ON i.id=p.invoice_id
             WHERE i.customer_id=:cid AND REPLACE(p.created,' ','T')<=:stamp)
            + (SELECT COALESCE(SUM(amount),0) FROM customer_payments
               WHERE customer_id=:cid AND REPLACE(created,' ','T')<=:stamp)''',
            {'cid':customer_id,'stamp':through}).fetchone()
    else:
        due=con.execute('SELECT COALESCE(SUM(total-paid),0) FROM invoices WHERE customer_id=?',(customer_id,)).fetchone()[0]
        deposits=con.execute('SELECT COALESCE(SUM(amount),0) FROM customer_payments WHERE customer_id=?',(customer_id,)).fetchone()[0]
    net=round(float(due)-float(deposits)+opening_amount(customer_id),2)
    return (max(0,net),max(0,-net))

DEFAULT_SETTINGS={'shop_name':'AS COCONUT TRADERS','phone':'9361866945 / 7418989798','address':'A-49, New Kamaraj Vegetable Market, Kallurani, Tamil Nadu 627808','email':'info@ascoconuttraders.in','website':'ascoconuttraders.in','gstin':'','logo_path':str(BASE_DIR/'AS_Coconut_Traders_Logo.png')}
def setting(key):
    r=con.execute('SELECT value FROM business_settings WHERE key=?',(key,)).fetchone()
    return r[0] if r else DEFAULT_SETTINGS.get(key,'')

# Populate missing/blank shop identity fields without overwriting user-customized settings.
for _key in ('address', 'email'):
    _existing = con.execute('SELECT value FROM business_settings WHERE key=?', (_key,)).fetchone()
    if _existing is None or not _existing[0].strip():
        con.execute('INSERT OR REPLACE INTO business_settings(key,value) VALUES(?,?)', (_key, DEFAULT_SETTINGS[_key]))
con.commit()

# Initialize once from all known historical invoice numbers, including recycle bin.
_old_numbers = [r[0] for r in con.execute('SELECT number FROM invoices')]
_old_numbers += [r[0] for r in con.execute('SELECT invoice_number FROM deleted_invoices')]
_max_sequence = max([int(n.rsplit('/',1)[-1]) for n in _old_numbers if n.rsplit('/',1)[-1].isdigit()] or [0])
con.execute('UPDATE invoice_sequence SET last_number=MAX(last_number,?) WHERE id=1',(_max_sequence,))
con.commit()

def money(v):return f'₹{float(v):,.2f}'
def num(s,nonnegative=True):
    v=float(s)
    if not (v==v and abs(v)!=float('inf')) or (nonnegative and v<0):raise ValueError('Enter a valid non-negative number')
    return v

def currency(value):
    try:
        amount=Decimal(str(value))
        if not amount.is_finite() or amount<0 or amount>Decimal('999999999999.99'):
            raise ValueError('Enter a valid, non-negative rupee amount.')
        rounded=amount.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        if rounded!=amount:
            raise ValueError('Enter at most two decimal places for a payment.')
        return float(rounded)
    except InvalidOperation:
        raise ValueError('Enter a valid rupee amount.') from None

def line_amount(qty,rate,tax=0):
    try:
        amount=Decimal(str(qty))*Decimal(str(rate))*(1+Decimal(str(tax))/100)
        return currency(amount.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP))
    except InvalidOperation:
        raise ValueError('Check the quantity, rate and tax.') from None

def rows(q,args=()):return con.execute(q,args).fetchall()
def combo_id(s):return int(s.split(' | ',1)[0]) if ' | ' in s else None

def refresh_combo(cb,query,blank=False):
    current=cb.get(); opts=[f'{a} | {b}' for a,b in rows(query)]; cb['values']=([''] if blank else [])+opts
    if current in cb['values']:cb.set(current)
    elif opts and not blank:cb.set(opts[0])
    else:cb.set('')

def entry(parent,label,row,col=0,width=22):
    ttk.Label(parent,text=label).grid(row=row,column=col*2,sticky='w',padx=5,pady=5)
    e=ttk.Entry(parent,width=width);e.grid(row=row,column=col*2+1,sticky='ew',padx=5,pady=5);return e

def table(parent,cols,widths=None):
    frame=ttk.Frame(parent);frame.pack(fill='both',expand=True,padx=8,pady=8)
    tree=ttk.Treeview(frame,columns=cols,show='headings',height=13)
    for i,c in enumerate(cols):tree.heading(c,text=c);tree.column(c,width=(widths[i] if widths else 120),anchor='w')
    sb=ttk.Scrollbar(frame,orient='vertical',command=tree.yview);tree.configure(yscrollcommand=sb.set)
    tree.pack(side='left',fill='both',expand=True);sb.pack(side='right',fill='y');return tree

def fill(tree,data):
    tree.delete(*tree.get_children())
    tree.tag_configure('alt',background='#F6F9F8')
    for i,r in enumerate(data):tree.insert('', 'end',values=r,tags=('alt',) if i%2 else ())

root=tk.Tk()
root.title(APP)
ui=Display(root,DATA)
ui.role=ROLE
locale=ui.locale=Localizer(root,ui,billing_options)
messagebox=Dialogs(messagebox,locale)
root.geometry(f'{min(ui.px(1480),root.winfo_screenwidth()-20)}x{min(ui.px(950),root.winfo_screenheight()-80)}')
root.minsize(920,570)
style=configure(root,ui)
def navigate(name):
    if name in nav.buttons:nb.select(tab_pages[name])
nav=Navigation(root,ui,BASE_DIR/'AS_Coconut_Traders_Header_Logo.png',navigate)
home_page=next(iter(nav.buttons))
page_title=tk.StringVar(value=home_page)
today_text=tk.StringVar()
header=Header(root,ui,page_title,today_text,nav.toggle,lambda:backup(),lambda:navigate('New Bill'))
nb=ttk.Notebook(root,style='NoTabs.TNotebook')
nb.pack(fill='both',expand=True,padx=(8,1),pady=(6,0))
tabs={}
tab_pages={}
tab_canvases={}

def add_scrollable_page(name):
    page=ttk.Frame(nb)
    if name in nav.buttons:nb.add(page,text=name)
    else:page._inactive_page=True
    canvas=tk.Canvas(page,bg=BG,highlightthickness=0,borderwidth=0)
    scroll=ttk.Scrollbar(page,orient='vertical',command=canvas.yview)
    xscroll=ttk.Scrollbar(page,orient='horizontal',command=canvas.xview)
    canvas.configure(yscrollcommand=scroll.set,xscrollcommand=xscroll.set)
    page.columnconfigure(0,weight=1)
    page.rowconfigure(0,weight=1)
    scroll.grid(row=0,column=1,sticky='ns')
    canvas.grid(row=0,column=0,sticky='nsew')
    content=ttk.Frame(canvas)
    window=canvas.create_window((0,0),window=content,anchor='nw')
    def resize_content(event=None):
        available=canvas.winfo_width()
        # Some legacy forms have wide tables. Keep their actions reachable at any DPI.
        natural=content.winfo_reqwidth()
        if name in ('Dashboard','Account overview'):natural=ui.px(575)
        if name=='Dashboard' and ROLE=='all':
            natural=ui.px(810)
            height=max(canvas.winfo_height(),ui.px(480))
            if int(canvas.itemcget(window,'height'))!=height:canvas.itemconfigure(window,height=height)
        if name in ('New Bill','Purchases'):natural=ui.px(685)
        if name=='Profit & Loss':natural=ui.px(795)
        if name=='Customers':natural=ui.px(804)
        width=max(available,natural)
        if width>available:
            xscroll.grid(row=1,column=0,sticky='ew')
        else:
            xscroll.grid_remove()
            canvas.xview_moveto(0)
        if int(canvas.itemcget(window,'width'))!=width:canvas.itemconfigure(window,width=width)
        canvas.configure(scrollregion=canvas.bbox('all'))
    content.bind('<Configure>',resize_content)
    canvas.bind('<Configure>',resize_content)
    tabs[name]=content
    tab_pages[name]=page
    tab_canvases[name]=canvas
    ui.listen(lambda:canvas.after_idle(resize_content))
    return content

for name in dict.fromkeys([*nav.buttons,*(item for _,names in Navigation.groups for item in names)]):
    add_scrollable_page(name)

def scroll_current_page(event):
    if isinstance(event.widget,(ttk.Combobox,ttk.Scrollbar,tk.Listbox,tk.Text)):return
    if str(event.widget).startswith(str(nav.frame)):
        nav.menu.yview_scroll(-1 if event.num==4 or event.delta>0 else 1,'units')
        return 'break'
    direction=-1 if event.num==4 or event.delta>0 else 1
    if isinstance(event.widget,ttk.Treeview):
        start,end=event.widget.yview()
        if end-start<.9999:return
    page=tab_canvases[nb.tab(nb.select(),'text')]
    if page.bbox('all') and page.bbox('all')[3]>page.winfo_height():
        page.yview_scroll(direction,'units')
    return 'break'
for wheel_event in ('<MouseWheel>','<Button-4>','<Button-5>'):
    root.bind_all(wheel_event,scroll_current_page,add='+')

def highlight_active_tab(event=None):
    name=nb.tab(nb.select(),'text')
    nav.highlight(name)
    page_title.set(name)
    if ROLE=='stock':
        header.primary.set(command=lambda:navigate('Products & Stock' if name=='Purchases' else 'Purchases'))
    elif ROLE=='all' and name=='Purchases':
        header.primary.set(command=save_purchase_form)
    elif name=='Customers':
        header.primary.set(command=save_customer_form)
        refresh_customers()
        refresh_opening_table()
    elif name=='New Bill':
        header.primary.set(command=create_invoice)
        refresh_account_preview()
    else:
        header.primary.set(command=lambda:navigate('New Bill'))
    if name=='Customer Ledger':
        refresh_ledger_customers()
        refresh_ledger()
        refresh_account_payment_history()
    elif name=='Dashboard' and ROLE=='all':home.refresh()
    elif name in ('Account overview','Dashboard'):refresh_dashboard()
    elif name=='Profit & Loss':refresh_profit_loss()
    elif name=='Purchase history':refresh_purchases()
    elif name=='Packing Bags':refresh_bag_management()
    elif name=='Supplier accounts':refresh_supplier_accounts();v66_refresh_management()
    elif name=='Daily Stock Register' and valid_stock_date():refresh_daily_stock_register()
    elif name=='Daily & Customer Sales':
        refresh_sales_customers()
        refresh_sales_report()
    elif name=='Recycle Bin':refresh_recycle()
    elif name=='Reports & Backup':refresh_reports()
    elif name=='Payments & History':refresh_history()

def refresh_clock():
    today=datetime.now()
    formatted=today.strftime('%a, %d %b %Y')
    if formatted!=today_text.get():
        today_text.set(formatted)
        bill_calendar.rollover()
        if ROLE=='full':refresh_dashboard()
        elif ROLE=='all':
            if page_title.get()=='Dashboard':home.refresh()
            if page_title.get()=='Account overview':refresh_dashboard()
    bill_datetime.set(today.strftime('%d %b %Y   %I:%M %p'))
    root.after(30000,refresh_clock)

if ROLE=='all':
    home=OwnerDashboard(DATA,page=tabs['Dashboard'],ui=ui)
dashboard=tabs['Account overview' if ROLE=='all' else 'Dashboard']
def dashboard_invoice():
    selected=recent_tree.selection()
    if not selected:return messagebox.showinfo('Open invoice','Select an invoice first.')
    open_old_bill_pdf(int(selected[0]))

if ROLE in ('all','full'):
    overview=Dashboard(dashboard,ui,navigate,money,dashboard_invoice,lambda:delete_dashboard_invoice())
    metric_labels=overview.metrics
    recent_tree=overview.recent
    sales_chart=overview.chart

def balance_totals():
    balances=customer_account_totals()
    walkin=con.execute('SELECT COALESCE(SUM(total-paid),0) FROM invoices WHERE customer_id IS NULL').fetchone()[0]
    due=sum(max(0,round(row[-1],2)) for row in balances)+max(0,walkin)
    advance=sum(max(0,-round(row[-1],2)) for row in balances)
    return balances,due,advance

def refresh_dashboard():
    if ROLE not in ('all','full'):return
    sales,received=con.execute('SELECT COALESCE(SUM(total),0),COALESCE(SUM(paid),0) FROM invoices').fetchone()
    received+=con.execute('SELECT COALESCE(SUM(amount),0) FROM customer_payments').fetchone()[0]
    balances,due,advance=balance_totals()
    daily=daily_closing_totals(datetime.now().date().isoformat())
    overview.refresh(con,balances,dict(sales=sales,received=received,due=due,extra=advance),daily,fill)

# Detailed daily and customer sales report. Dates use the saved invoice timestamp.
def field_headers(parent, titles):
    """Stack captions above fields so labels do not compete for horizontal space."""
    for col,title in enumerate(titles):
        ttk.Label(parent,text=title,foreground=MUTED,font=ui.font(14,'bold')).grid(
            row=0,column=col,sticky='w',padx=5,pady=(0,4))

def statement_summary(parent):
    label=ttk.Label(parent,font=ui.font(16,'bold'),foreground=INK,justify='left',
                    wraplength=ui.px(720))
    label.pack(fill='x',padx=15,pady=6)
    label.bind('<Configure>',lambda e:label.configure(wraplength=max(1,e.width-2)))
    return label

report_tab=tabs['Daily & Customer Sales']
filters=ttk.LabelFrame(report_tab,text='Filter invoices',padding=10)
filters.pack(fill='x',padx=8,pady=8)
field_headers(filters,('From (YYYY-MM-DD)','To (YYYY-MM-DD)','Customer'))
filters.columnconfigure(2,weight=1)
from_date=ttk.Entry(filters,width=12)
to_date=ttk.Entry(filters,width=12)
sales_customer=ttk.Combobox(filters,state='readonly',width=18)
for col,widget in enumerate((from_date,to_date,sales_customer)):
    widget.grid(row=1,column=col,sticky='ew',padx=5)
report_totals=statement_summary(report_tab)
report_book=ttk.Notebook(report_tab);report_book.pack(fill='both',expand=True,padx=8,pady=5)
daily_page=ttk.Frame(report_book);detail_page=ttk.Frame(report_book)
report_book.add(daily_page,text='Daily totals')
report_book.add(detail_page,text='Invoices by customer')
daily_tree=table(daily_page,('Date','Bills','Sales','Received','Balance'),(148,78,146,146,146))
detail_tree=table(detail_page,('Invoice ID','Date & Time','Invoice No','Customer','Phone','Total','Paid','Due'),
                  (48,146,155,130,102,98,98,98))
detail_tree.configure(displaycolumns=('Date & Time','Invoice No','Customer','Phone','Total','Paid','Due'))
for tree,columns in ((daily_tree,('Bills','Sales','Received','Balance')),(detail_tree,('Total','Paid','Due'))):
    tree.configure(height=9)
    for col in columns:
        tree.heading(col,anchor='e')
        tree.column(col,anchor='e')
def refresh_sales_report():
    customer=sales_customer.get();cid=combo_id(customer)
    where=[];params=[]
    for val,op in [(from_date.get().strip(),'>='),(to_date.get().strip(),'<')]:
        if val:
            try: datetime.strptime(val,'%Y-%m-%d')
            except ValueError:messagebox.showerror('Invalid date','Use YYYY-MM-DD');return
            where.append('substr(i.created,1,10) '+op+' ?')
            if op=='<':
                from datetime import timedelta
                val=(datetime.strptime(val,'%Y-%m-%d')+timedelta(days=1)).strftime('%Y-%m-%d')
            params.append(val)
    if from_date.get().strip() and to_date.get().strip() and from_date.get().strip()>to_date.get().strip():
        messagebox.showerror('Invalid range','From date must not be after To date');return
    if cid is not None:where.append('i.customer_id=?');params.append(cid)
    elif customer=='Walk-in':where.append('i.customer_id IS NULL')
    clause=(' WHERE '+' AND '.join(where)) if where else ''
    base=' FROM invoices i LEFT JOIN customers c ON c.id=i.customer_id'+clause
    detail=rows('SELECT i.id,i.created,i.number,COALESCE(c.name,"Walk-in Customer"),COALESCE(c.phone,""),i.total,i.paid,i.total-i.paid'+base+' ORDER BY i.created DESC,i.id DESC',tuple(params))
    fill(detail_tree,[(a,b.replace('T',' '),n,c,ph,money(t),money(p),money(d)) for a,b,n,c,ph,t,p,d in detail])
    daily=rows('SELECT substr(i.created,1,10),COUNT(*),SUM(i.total),SUM(i.paid),SUM(i.total-i.paid)'+base+' GROUP BY substr(i.created,1,10) ORDER BY substr(i.created,1,10) DESC',tuple(params))
    fill(daily_tree,[(d,n,money(t),money(p),money(b)) for d,n,t,p,b in daily])
    noun='bill' if len(detail)==1 else 'bills'
    locale.update(report_totals,f'{len(detail)} {noun}   |   Sales: {money(sum(x[5] for x in detail))}   |   Received: {money(sum(x[6] for x in detail))}   |   Balance: {money(sum(x[7] for x in detail))}')
def refresh_sales_customers():
    old=sales_customer.get();opts=['All Customers','Walk-in']+[f'{a} | {b}' for a,b in rows('SELECT id,name FROM customers ORDER BY name')]
    sales_customer['values']=opts;sales_customer.set(old if old in opts else opts[0])
def report_invoice_id():
    sel=detail_tree.selection()
    if not sel:messagebox.showinfo('Select invoice','Choose an invoice in the Invoices by customer tab.');return None
    return int(detail_tree.item(sel[0])['values'][0])
def report_open_pdf():
    iid=report_invoice_id()
    if iid:
        try:open_pdf(existing_or_rebuilt_pdf(iid))
        except Exception as e:messagebox.showerror('PDF error',str(e))
def report_share():
    iid=report_invoice_id()
    if iid:share_invoice_whatsapp(iid)
ttk.Button(filters,text='Apply filter',command=refresh_sales_report).grid(row=1,column=3,padx=5)
ttk.Button(filters,text='Clear',style='Soft.TButton',command=lambda:(from_date.delete(0,'end'),to_date.delete(0,'end'),sales_customer.set('All Customers'),refresh_sales_report())).grid(row=1,column=4,padx=5)
actions=ttk.Frame(detail_page);actions.pack(fill='x',padx=4,pady=5)
ttk.Button(actions,text='Open PDF',command=report_open_pdf).pack(side='left',padx=5)
ttk.Button(actions,text='Share on WhatsApp',style='Soft.TButton',command=report_share).pack(side='left',padx=5)
# Customer account ledger: payments are customer-level, never tied to a particular invoice.
# This allows weekly/monthly settlement and preserves individual invoice history.
ledger_tab=tabs['Customer Ledger']
ledger_top=ttk.LabelFrame(ledger_tab,text='Account statement',padding=10)
ledger_top.pack(fill='x',padx=10,pady=8)
field_headers(ledger_top,('Customer','Period','From (YYYY-MM-DD)','To (YYYY-MM-DD)'))
ledger_top.columnconfigure(0,weight=1)
ledger_customer=ttk.Combobox(ledger_top,state='readonly',width=15)
ledger_period=ChoiceBox(ledger_top,locale,state='readonly',values=['This Week','This Month','All Time','Custom Dates'],width=13)
ledger_period.set('This Month')
ledger_from=ttk.Entry(ledger_top,width=12)
ledger_to=ttk.Entry(ledger_top,width=12)
for col,widget in enumerate((ledger_customer,ledger_period,ledger_from,ledger_to)):
    widget.grid(row=1,column=col,sticky='ew',padx=5)
ledger_summary=statement_summary(ledger_tab)
locale.update(ledger_summary,'Select a customer to view their account')
ledger_tree=table(ledger_tab,('Date & Time','Type','Reference','Debit (Sales)','Credit (Payment)','Running Balance'),
                  (160,130,166,98,105,115))
ledger_tree.configure(height=6)
for col,title in [('Debit (Sales)','Sales'),('Credit (Payment)','Payments'),('Running Balance','Balance')]:
    ledger_tree.heading(col,text=title,anchor='e')
    ledger_tree.column(col,anchor='e')

def refresh_ledger_customers():
    selected=combo_id(ledger_customer.get())
    opts={i:f'{i} | {name}' for i,name in rows('SELECT id,name FROM customers ORDER BY name,id')}
    ledger_customer['values']=list(opts.values())
    # Renaming must keep the same account selected, even when its sort position changes.
    ledger_customer.set(opts.get(selected,'') if selected is not None else next(iter(opts.values()),''))

def ledger_dates():
    from datetime import timedelta
    now=datetime.now().date();mode=ledger_period.get()
    if mode=='This Week':start=now-timedelta(days=now.weekday());end=now
    elif mode=='This Month':start=now.replace(day=1);end=now
    elif mode=='All Time':return '0001-01-01','9999-12-31'
    else:
        start=datetime.strptime(ledger_from.get().strip(),'%Y-%m-%d').date()
        end=datetime.strptime(ledger_to.get().strip(),'%Y-%m-%d').date()
        if start>end:raise ValueError('From date cannot be after To date')
    return start.isoformat(),end.isoformat()

def refresh_ledger():
    try:
        cid=combo_id(ledger_customer.get())
        if cid is None:
            fill(ledger_tree,[])
            locale.update(ledger_summary,'Select a customer to view their account')
            return
        start,end=ledger_dates()
        # All invoice payments (at billing or later) are represented as separate credits.
        # The invoices.paid field is only a cached total; do not sum it as another credit.
        events=[]
        for created,number,total,iid in rows('SELECT created,number,total,id FROM invoices WHERE customer_id=?',(cid,)):
            events.append((created,'Invoice',number,float(total),0.,'I'+str(iid)))
        for created,amount,method,iid,pid in rows('SELECT p.created,p.amount,COALESCE(p.method,""),i.id,p.id FROM payments p JOIN invoices i ON i.id=p.invoice_id WHERE i.customer_id=?',(cid,)):
            events.append((created,'Payment',method+' / Invoice '+str(iid),0.,float(amount),'P'+str(pid)))
        for created,amount,method,ref,pid in rows('SELECT created,amount,method,COALESCE(reference,""),id FROM customer_payments WHERE customer_id=?',(cid,)):
            events.append((created,'Account Payment',method+(' / '+ref if ref else ''),0.,float(amount),'C'+str(pid)))
        events.sort(key=lambda x:(x[0],x[5]))
        # The opening due (+) or advance (-) precedes every reporting period,
        # including All Time. Only actual transactions belong in debit/credit totals.
        prior=sum(e[3]-e[4] for e in events if e[0][:10]<start)
        opening=round(opening_amount(cid)+prior,2) or 0.
        current=opening;shown=[];sales=received=0.
        for dt,kind,ref,debit,credit,_ in events:
            if not start<=dt[:10]<=end:continue
            current=round(current+debit-credit,2) or 0.
            sales+=debit;received+=credit
            shown.append((dt.replace('T',' '),kind,ref,money(debit) if debit else '',money(credit) if credit else '',money(current)))
        fill(ledger_tree,shown)
        ledger_summary._totals=(opening,sales,received,current)
        locale.update(ledger_summary,f'Opening: {money(opening)}   |   Purchases: {money(sales)}   |   Payments: {money(received)}   |   Closing Balance: {money(current)}')
        return True
    except (ValueError,TypeError) as ex:messagebox.showerror('Ledger date error',str(ex))

ttk.Button(ledger_top,text='View',command=refresh_ledger).grid(row=1,column=4,padx=5)
ledger_exports=ttk.Frame(ledger_tab)
ledger_exports.pack(fill='x',padx=8,pady=(0,6))
ledger_pay=ttk.LabelFrame(ledger_tab,text='Receive an account payment',padding=10)
ledger_pay.pack(fill='x',padx=10,pady=8)
field_headers(ledger_pay,('Amount (₹)','Method','Reference (optional)'))
ledger_pay.columnconfigure(2,weight=1)
ledger_amount=ttk.Entry(ledger_pay,width=14)
ledger_method=ChoiceBox(ledger_pay,locale,state='readonly',values=['Cash','UPI','Bank Transfer','Card'],width=14)
ledger_method.set('UPI')
ledger_reference=ttk.Entry(ledger_pay,width=18)
for col,widget in enumerate((ledger_amount,ledger_method,ledger_reference)):
    widget.grid(row=1,column=col,sticky='ew',padx=5)
def save_account_payment():
    try:
        cid=combo_id(ledger_customer.get());amount=currency(ledger_amount.get())
        if cid is None or amount<=0:raise ValueError('Choose customer and enter a positive payment')
        due=customer_balance(cid)
        # Advance receipts are allowed: a negative customer balance represents available credit.
        if not messagebox.askyesno('Confirm payment',f'Record {money(amount)} from {ledger_customer.get()}?\nCurrent due: {money(due)}\nBalance after: {money(due-amount)}'):return
        with con:con.execute('INSERT INTO customer_payments(customer_id,created,amount,method,reference) VALUES(?,?,?,?,?)',(cid,datetime.now().isoformat(timespec='seconds'),amount,ledger_method.get(),ledger_reference.get().strip()))
        ledger_amount.delete(0,'end');ledger_reference.delete(0,'end')
        refresh_ledger();refresh_account_payment_history();refresh_dashboard();messagebox.showinfo('Saved','Payment recorded in customer account')
    except (ValueError,sqlite3.Error) as ex:messagebox.showerror('Payment error',str(ex))
ttk.Button(ledger_pay,text='Save payment',command=save_account_payment).grid(row=1,column=3,padx=5)

# V40: Account payments are separate; invoice-linked advances are reversed
# with the invoice and restored with it. Standalone customer advances remain.
account_history_frame=ttk.LabelFrame(ledger_tab,text='Account payment history',padding=8)
account_history_frame.pack(fill='x',padx=10,pady=5)
account_history_tree=ttk.Treeview(account_history_frame,columns=('ID','Date','Amount','Method','Reference'),show='headings',height=5)
for col,width in [('ID',55),('Date',170),('Amount',125),('Method',115),('Reference',270)]:
    anchor='e' if col=='Amount' else 'w'
    account_history_tree.heading(col,text=col,anchor=anchor)
    account_history_tree.column(col,width=width,anchor=anchor)
account_history_scroll=ttk.Scrollbar(account_history_frame,orient='vertical',command=account_history_tree.yview)
account_history_tree.configure(yscrollcommand=account_history_scroll.set)
account_history_frame.columnconfigure(0,weight=1)
account_history_tree.grid(row=0,column=0,sticky='ew')
account_history_scroll.grid(row=0,column=1,sticky='ns')
account_controls=ttk.Frame(account_history_frame)
account_controls.grid(row=1,column=0,columnspan=2,sticky='ew',pady=(8,0))
def refresh_account_payment_history():
    account_history_tree.delete(*account_history_tree.get_children())
    cid=combo_id(ledger_customer.get())
    if cid is None:return
    for pid,created,amount,method,ref in rows('SELECT id,created,amount,method,reference FROM customer_payments WHERE customer_id=? ORDER BY id DESC',(cid,)):
        account_history_tree.insert('', 'end', iid=str(pid),values=(pid,created[:19].replace('T',' '),money(amount),method,ref))
def delete_selected_account_payment():
    selected=account_history_tree.selection()
    if not selected:return messagebox.showinfo('Select payment','Select a payment from Customer Account Payment History.')
    pid=int(selected[0])
    rec=con.execute('SELECT customer_id,amount,created,reference FROM customer_payments WHERE id=?',(pid,)).fetchone()
    if not rec:return messagebox.showerror('Not found','Payment already deleted.')
    cid,amount,created,ref=rec
    if cid!=combo_id(ledger_customer.get()):return messagebox.showerror('Customer changed','Refresh the history and select the payment again.')
    if not messagebox.askyesno('Confirm payment deletion',f'Delete this customer account payment?\n\nAmount: {money(amount)}\nDate: {created}\nReference: {ref}\n\nThis changes the customer balance and dashboard. It does NOT delete an invoice.\n\nAn automatic backup will be created first.'):
        return
    try:automatic_backup(force=True)
    except (OSError,RuntimeError,ValueError,sqlite3.Error) as ex:
        return messagebox.showerror('Payment retained',f'Backup failed. {ex}')
    with con:
        con.execute('DELETE FROM customer_payments WHERE id=? AND customer_id=?',(pid,cid))
    refresh_account_payment_history();refresh_ledger();refresh_dashboard()
    messagebox.showinfo('Payment deleted','Selected account payment removed. Customer balance and dashboard refreshed.')
ttk.Button(account_controls,text='Delete selected payment',style='Danger.TButton',command=delete_selected_account_payment).pack(side='right')
# V40: One-time cleanup of legacy orphan advances left by earlier bill deletions.
# This never selects normal standalone deposits or advances belonging to live invoices.
def reconcile_orphan_invoice_advances():
    candidates=rows("""SELECT cp.id,c.name,cp.amount,cp.reference,cp.created
       FROM customer_payments cp JOIN customers c ON c.id=cp.customer_id
       WHERE cp.reference LIKE 'Advance received with ASCT/%'
       AND NOT EXISTS (SELECT 1 FROM invoices i
                       WHERE i.number=substr(cp.reference,length('Advance received with ')+1)
                         AND i.customer_id=cp.customer_id)
       ORDER BY cp.id""")
    if not candidates:
        return messagebox.showinfo('Advance reconciliation','No orphan invoice-linked advances found. Standalone advances are unchanged.')
    total=sum(float(r[2]) for r in candidates)
    preview='\n'.join(f'ID {pid} | {name} | {money(amt)} | {ref}' for pid,name,amt,ref,created in candidates[:15])
    if len(candidates)>15:preview+=f'\n... and {len(candidates)-15} more'
    if not messagebox.askyesno('Review orphan advances',
        f'{len(candidates)} invoice-linked advance(s) have no matching active invoice.\n'
        f'Total: {money(total)}\n\n{preview}\n\n'
        'These could belong to deleted bills. Remove ONLY these orphan credits?\n'
        'A database backup will be created first. Standalone customer advances will NOT be deleted.'):
        return
    try:
        backup=DATA/('billing_before_advance_reconcile_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.db')
        # SQLite online backup is consistent even when the application has an open connection.
        verified_backup(backup)
        with con:
            con.executemany('DELETE FROM customer_payments WHERE id=?',[(r[0],) for r in candidates])
        refresh_all()
        messagebox.showinfo('Advance reconciliation complete',
            f'Removed {len(candidates)} orphan advance credit(s), total {money(total)}.\n\nBackup: {backup}')
    except Exception as ex:
        messagebox.showerror('Advance reconciliation failed',str(ex))

ttk.Button(account_controls,text='Review advances from deleted bills',style='Soft.TButton',
           command=reconcile_orphan_invoice_advances).pack(side='left')

ledger_customer.bind('<<ComboboxSelected>>',lambda event:(refresh_ledger(),refresh_account_payment_history()),add='+')

def export_ledger_csv():
    if not ledger_customer.get():return
    if not refresh_ledger():return
    path=filedialog.asksaveasfilename(defaultextension='.csv',filetypes=[('CSV files','*.csv')],initialfile='Customer_Statement.csv')
    if not path:return
    with open(path,'w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(['Customer',ledger_customer.get()]);w.writerow(['Summary',ledger_summary.cget('text')]);w.writerow(['Date & Time','Type','Reference','Debit (Sales)','Credit (Payment)','Running Balance'])
        for item in ledger_tree.get_children():w.writerow(ledger_tree.item(item)['values'])
    messagebox.showinfo('Exported','Customer statement saved')
ttk.Button(ledger_exports,text='Export CSV',style='Soft.TButton',command=export_ledger_csv).pack(side='left',padx=5)

def statement_period(start,end):
    if ledger_period.get()=='All Time':
        return 'அனைத்து நாட்களும்' if billing_options.bill_language=='ta' else 'All time'
    return f'{start} - {end}'

def save_statement_pdf():
    from asct_statement import Statement
    try:
        cid=combo_id(ledger_customer.get())
        if cid is None:raise ValueError('Select a customer first')
        if not refresh_ledger():return
        start,end=ledger_dates()
        name,phone=con.execute('SELECT name,COALESCE(phone,"") FROM customers WHERE id=?',(cid,)).fetchone()
        folder=DATA/'Customer_Statements'/f'{safe_folder(name)}_{cid}'
        folder.mkdir(parents=True,exist_ok=True)
        path=folder/f'Statement_{start}_{end}{billing_options.suffix}.pdf'
        period=statement_period(start,end)
        data=dict(number=f'Statement {cid}',name=name,phone=phone,period=period,
                  entries=[ledger_tree.item(item)['values'] for item in ledger_tree.get_children()],
                  totals=[money(value) for value in ledger_summary._totals])
        shop={key:setting(key).strip() for key in ('shop_name','phone')}
        doc=Statement(data,shop,receipt_logo(),billing_options.paper,billing_options.bill_language)
        with tempfile.NamedTemporaryFile(dir=folder,suffix='.pdf',delete=False) as tmp:
            temp_path=Path(tmp.name)
        try:
            doc.save(temp_path)
            os.replace(temp_path,path)
        finally:
            temp_path.unlink(missing_ok=True)
        if messagebox.askyesno('Statement saved',f'PDF saved:\n{path}\n\nOpen now?'):open_pdf(path)
        return path
    except Exception as ex:messagebox.showerror('Statement PDF error',str(ex))

def share_statement_whatsapp():
    cid=combo_id(ledger_customer.get())
    if cid is None:return messagebox.showinfo('Select customer','Select a customer first')
    name,phone=con.execute('SELECT name,COALESCE(phone,"") FROM customers WHERE id=?',(cid,)).fetchone()
    digits=re.sub(r'\D','',phone)
    if len(digits)==10:digits='91'+digits
    if not 11<=len(digits)<=15:return messagebox.showwarning('Mobile number','Enter a valid customer mobile number in Customers')
    if not refresh_ledger():return
    period=statement_period(*ledger_dates())
    def label(text):
        return translate(text) if billing_options.bill_language=='ta' else text
    opening,sales,received,closing=ledger_summary._totals
    start_label='Opening Advance' if opening<0 else 'Opening Pending'
    end_label='Available advance' if closing<0 else 'Pending to pay'
    msg='\n'.join([setting('shop_name').strip(),f"{label('Customer')}  {name}",
                   f"{label('Account statement')}  {period}",f"{label(start_label)}  {money(abs(opening))}",
                   f"{label('Sales')}  {money(sales)}",f"{label('Payments received')}  {money(received)}",
                   f"{label(end_label)}  {money(abs(closing))}",label('Thank you.')])
    webbrowser.open(f'https://wa.me/{digits}?text={quote(msg)}')
    messagebox.showinfo('WhatsApp','WhatsApp Web opens with the statement summary. Review and click Send yourself. To send a PDF, first export it and attach the file manually.')

ttk.Button(ledger_exports,text='Statement PDF',style='Soft.TButton',command=save_statement_pdf).pack(side='left',padx=5)
ttk.Button(ledger_exports,text='Share on WhatsApp',style='Soft.TButton',command=share_statement_whatsapp).pack(side='left',padx=5)


# Customers
f=tabs['Customers']
customer_page=Customers(f,ui,money,currency,lambda:save_customer_form(),lambda:save_customer_for_bill(),
                        lambda:new_customer(),lambda:delete_customer(),lambda:show_bulk_openings(),
                        lambda:open_customer_ledger())
c_name,c_phone,c_addr,c_gstin,c_pending,c_advance=customer_page.fields
customer_tree=customer_page.tree

def refresh_customers():
    customer_page.refresh(con)

def selected_customer_id():
    selected=customer_tree.selection()
    return int(selected[0]) if selected else None

def discard_customer_changes():
    return not customer_page.dirty() or messagebox.askyesno(
        'Unsaved customer','Discard unsaved customer changes?',default='no')

def new_customer():
    if not discard_customer_changes():return
    customer_page.load()
    customer_page.search.set('')
    c_name.focus_set()
    return True

def new_customer_from_bill():
    if not close_bulk_openings():return
    if not new_customer():return
    navigate('Customers')
    tab_canvases['Customers'].yview_moveto(0)
    root.after_idle(c_name.focus_set)

def load_customer_for_edit(_=None):
    cid=selected_customer_id()
    if cid is None or customer_page.editing==cid:return
    if not discard_customer_changes():
        last=customer_page.editing
        if last and customer_tree.exists(str(last)):customer_tree.selection_set(str(last))
        else:customer_tree.selection_remove(customer_tree.selection())
        return
    customer_page.load(cid)
    tab_canvases['Customers'].yview_moveto(0)
customer_tree.bind('<<TreeviewSelect>>',load_customer_for_edit)

def open_customer_ledger():
    cid=selected_customer_id()
    if cid is None:return messagebox.showwarning('Select customer','Select a customer first.')
    refresh_ledger_customers()
    ledger_customer.set(f'{cid} | {customer_page.records[cid][1]}')
    navigate('Customer Ledger')
    refresh_ledger()
    refresh_account_payment_history()

def opening_backup():
    path=DATA/'Backups'/('Before_Opening_Balances_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.db')
    verified_backup(path)
    if not path.is_file() or path.stat().st_size==0:raise OSError('Backup failed')
    return path

def opening_label(value):
    kind='Pending' if value>0 else 'Advance' if value<0 else 'Settled'
    return f'{locale.text(kind)}  {money(abs(value))}'

def _save_contact(cid):
    name,phone,address,gstin=customer_page.raw()[:4]
    if not name:
        messagebox.showerror('Missing','Customer name required')
        c_name.focus_set()
        return
    try:
        old=opening_amount(cid)
        # An update invoked before a selection event must not blank a saved balance.
        if cid and customer_page.editing!=cid:
            if customer_page.editing is not None:raise ValueError('Select a customer in the table first.')
            amount=old
        else:
            amount=customer_page.amount()
        backup_path=''
        if cid:
            if old!=customer_page.previous and customer_page.editing==cid:
                raise ValueError('Opening balance changed. Reload the customer and try again.')
            prompt=f'#{cid}  ·  {name}'
            if old!=amount:
                prompt+='\n\n'+opening_label(old)+'  →  '+opening_label(amount)+'\n'+locale.text(
                    'Replace the opening balance? A backup will be saved first. Existing bills stay unchanged.')
            else:
                prompt+='\n\n'+locale.text('Save changes to this customer?')
            if not messagebox.askyesno('Update customer',prompt,default='no'):return
            if old!=amount:backup_path=opening_backup()
        with con:
            if cid:
                changed=con.execute('UPDATE customers SET name=?,phone=?,address=?,gstin=? WHERE id=?',
                                    (name,phone,address,gstin,cid))
                if changed.rowcount!=1 or opening_amount(cid)!=old:
                    raise ValueError('Opening balance changed. Reload the customer and try again.')
            else:
                cid=con.execute('INSERT INTO customers(name,phone,address,gstin) VALUES(?,?,?,?)',
                                (name,phone,address,gstin)).lastrowid
            write_opening(con,cid,old,amount,backup_path)
    except (ValueError,sqlite3.Error,OSError,RuntimeError) as ex:
        messagebox.showerror('Save failed',str(ex))
        return
    customer_page.load()
    customer_page.search.set('')
    refresh_all()
    customer_tree.see(str(cid))
    return cid

def add_customer():
    if customer_page.editing is not None:return update_customer()
    return _save_contact(None)

def update_customer():
    cid=customer_page.editing or selected_customer_id()
    if cid is None:
        messagebox.showwarning('Select customer','Select a customer in the table first.')
        return
    return _save_contact(cid)

def save_customer_form():
    if opening_frame.winfo_manager():return save_opening_balances()
    return update_customer() if customer_page.editing is not None else add_customer()

def save_customer_for_bill():
    old=combo_id(bill_customer.get())
    if cart and (old is None or old!=customer_page.editing) and not messagebox.askyesno(
            'New Bill','Use this customer on the current unsaved bill?',default='no'):return
    cid=save_customer_form()
    if not cid:return
    customer_search.set('')
    bill_customer.set(f'{cid} | {customer_page.records[cid][1]}')
    navigate('New Bill')
    refresh_account_preview()
    bill_qty.focus_set()

def delete_customer():
    cid=selected_customer_id()
    if cid is None:return messagebox.showwarning('Select customer','Select a customer first.')
    r=con.execute('SELECT name FROM customers WHERE id=?',(cid,)).fetchone()
    if not r:return
    linked=con.execute('SELECT COUNT(*) FROM invoices WHERE customer_id=?',(cid,)).fetchone()[0]
    payments=con.execute('SELECT COUNT(*) FROM customer_payments WHERE customer_id=?',(cid,)).fetchone()[0]
    # Do not destroy customers linked to recycled bills: their archived payloads may need restoration.
    archived=any(json.loads(payload)['invoice'][2]==cid for (payload,) in rows('SELECT payload FROM deleted_invoices'))
    opening=con.execute('SELECT 1 FROM customer_opening_balances WHERE customer_id=?',(cid,)).fetchone()
    if linked or payments or archived or opening:
        return messagebox.showwarning('Customer has history',f'Cannot delete {r[0]}. This customer has an opening balance, invoices, payments or recycled bills.\n\nUse Edit Customer to correct the name instead. Historical accounting data is protected.')
    try:
        saved=json.loads(DRAFT_FILE.read_text(encoding='utf-8')) if DRAFT_FILE.exists() else {}
    except (OSError,ValueError):
        return messagebox.showwarning('Draft error','Invalid draft file.')
    if ((cart and combo_id(bill_customer.get())==cid)
            or (isinstance(saved,dict) and saved.get('customer_id')==cid)
            or con.execute('SELECT 1 FROM held_bills WHERE customer_id=? LIMIT 1',(cid,)).fetchone()):
        return messagebox.showwarning('Customer has history','An unfinished bill uses this customer. Finish the bill first.')
    if not messagebox.askyesno('Delete customer',f'Delete {r[0]} permanently?'):return
    with con:con.execute('DELETE FROM customers WHERE id=?',(cid,))
    customer_page.load()
    refresh_all()

# Keep the bulk editor available for entering many older accounts.
opening_frame=ttk.LabelFrame(f,text='Customer Opening Balance - Simple Entry',padding=10)
opening_header=ttk.Frame(opening_frame)
opening_header.pack(fill='x',pady=(0,8))
ttk.Button(opening_header,text='Back to customers',style='Soft.TButton',command=lambda:close_bulk_openings()).pack(side='left')
ttk.Button(opening_header,text='SAVE ALL OPENING BALANCES',command=lambda:save_opening_balances()).pack(side='right')
ttk.Label(opening_frame,text='Double-click, type, Enter, then Save All').pack(anchor='w',pady=6)
opening_wrap=ttk.Frame(opening_frame)
opening_wrap.pack(fill='both',expand=True)
opening_table=ttk.Treeview(opening_wrap,columns=('ID','Customer','Phone','Opening Pending','Opening Advance','Net Preview'),show='headings',height=10)
for col,width in [('ID',55),('Customer',180),('Phone',120),('Opening Pending',145),('Opening Advance',145),('Net Preview',180)]:
    opening_table.heading(col,text=col);opening_table.column(col,width=width)
opening_scroll=ttk.Scrollbar(opening_wrap,orient='vertical',command=opening_table.yview)
opening_scroll.pack(side='right',fill='y')
opening_xscroll=ttk.Scrollbar(opening_wrap,orient='horizontal',command=opening_table.xview)
opening_xscroll.pack(side='bottom',fill='x')
opening_table.configure(yscrollcommand=opening_scroll.set,xscrollcommand=opening_xscroll.set)
opening_table.pack(fill='both',expand=True)
opening_values={}
opening_original={}
active_opening_editor=[None]

def opening_preview(cid):
    pending,advance=opening_values[cid]
    return opening_label(round(customer_page.records[cid][-1]+pending-advance,2))

def bulk_dirty():
    return active_opening_editor[0] is not None or any(
        round(due-credit,2)!=opening_original[cid] for cid,(due,credit) in opening_values.items())

def show_bulk_openings():
    if not new_customer():return
    customer_page.main.pack_forget()
    opening_frame.pack(fill='both',expand=True,padx=10,pady=8)
    refresh_opening_table()

def close_bulk_openings():
    if not opening_frame.winfo_manager():return True
    if bulk_dirty() and not messagebox.askyesno('Unsaved customer','Discard unsaved customer changes?',default='no'):return
    if active_opening_editor[0] is not None:
        active_opening_editor[0].destroy()
        active_opening_editor[0]=None
    opening_values.clear()
    opening_original.clear()
    opening_frame.pack_forget()
    customer_page.main.pack(fill='both',expand=True)
    return True

def refresh_opening_table():
    if not opening_frame.winfo_manager() or bulk_dirty():return
    opening_values.clear();opening_original.clear()
    opening_table.delete(*opening_table.get_children())
    for cid,cname,phone,_,_,opening,_ in sorted(customer_page.records.values(),key=lambda r:r[1].casefold()):
        old=opening_original[cid]=round(opening,2)
        opening_values[cid]=[max(0,old),max(0,-old)]
        opening_table.insert('','end',iid=str(cid),values=(cid,cname,phone,f'{max(0,old):.2f}',f'{max(0,-old):.2f}',opening_preview(cid)))

def edit_opening(event):
    iid=opening_table.identify_row(event.y);col=opening_table.identify_column(event.x)
    if not iid or col not in ('#4','#5'):return
    bbox=opening_table.bbox(iid,col)
    if not bbox:return
    if active_opening_editor[0] is not None:
        try:active_opening_editor[0].destroy()
        except tk.TclError:pass
    cid=int(iid);idx=0 if col=='#4' else 1
    widget=tk.Entry(opening_table);active_opening_editor[0]=widget
    widget.insert(0,f'{opening_values[cid][idx]:.2f}')
    widget.place(x=bbox[0],y=bbox[1],width=bbox[2],height=bbox[3])
    widget.focus_set();widget.select_range(0,'end')
    closed=[False]
    def finish(commit):
        if closed[0]:return 'break'
        if commit:
            try:
                value=currency(widget.get().strip() or '0')
            except ValueError as exc:
                closed[0]=True
                messagebox.showerror('Invalid amount',str(exc))
                closed[0]=False
                widget.focus_set()
                return 'break'
            opening_values[cid][idx]=value
            if value>0:opening_values[cid][1-idx]=0.
            vals=list(opening_table.item(iid,'values'))
            vals[3]=f'{opening_values[cid][0]:.2f}';vals[4]=f'{opening_values[cid][1]:.2f}'
            vals[5]=opening_preview(cid);opening_table.item(iid,values=vals)
        closed[0]=True
        if active_opening_editor[0] is widget:active_opening_editor[0]=None
        widget.destroy();return 'break'
    widget.bind('<Return>',lambda e:finish(True))
    widget.bind('<KP_Enter>',lambda e:finish(True))
    widget.bind('<Escape>',lambda e:finish(False))
    widget.bind('<FocusOut>',lambda e:finish(True))
opening_table.bind('<Double-1>',edit_opening)
def save_opening_balances():
    if active_opening_editor[0] is not None:
        active_opening_editor[0].event_generate('<Return>')
        if active_opening_editor[0] is not None:return
    changes=[]
    for cid,(pending,advance) in opening_values.items():
        old=opening_original[cid];new=round(pending-advance,2)
        if new!=old:changes.append((cid,old,new))
    if not changes:return messagebox.showinfo('No changes','No opening balances changed.')
    prompt=locale.text('Replace the opening balance? A backup will be saved first. Existing bills stay unchanged.')
    if not messagebox.askyesno('Confirm opening balance',f"{locale.text('Customers')}  ·  {len(changes)}\n\n{prompt}",icon='warning',default='no'):return
    try:
        path=opening_backup()
        with con:
            for cid,old,new in changes:
                if not con.execute('SELECT 1 FROM customers WHERE id=?',(cid,)).fetchone() or old!=opening_amount(cid):
                    raise ValueError('Opening balance changed. Reload the customer and try again.')
                write_opening(con,cid,old,new,path)
        opening_values.clear()
        refresh_all()
        messagebox.showinfo('Saved',f"{locale.text('Customers')}  ·  {len(changes)}\n{path}")
    except (OSError,ValueError,sqlite3.Error,RuntimeError) as exc:messagebox.showerror('Save failed',str(exc))

# Products
f=tabs['Products & Stock']
form=ttk.LabelFrame(f,text='Product details',padding=10)
form.pack(fill='x',padx=8,pady=8)
field_headers(form,('Product','Unit','Stock quantity','Cost per unit (₹)'))
form.columnconfigure(0,weight=3)
for col in (1,2,3):form.columnconfigure(col,weight=1)
p_name=ttk.Combobox(form,state='readonly',values=[n for n,u in STOCK_CATALOG],width=24)
p_unit=ttk.Entry(form,width=8)
p_unit.insert(0,'Nos')
def catalog_unit(_=None):
    chosen=p_name.get()
    p_unit.configure(state='normal')
    for name,unit in STOCK_CATALOG:
        if chosen==name:p_unit.delete(0,'end');p_unit.insert(0,unit);break
def select_catalog_product(_=None):
    catalog_unit()
    selected=p_name.get().strip()
    for item in product_tree.get_children():
        values=product_tree.item(item,'values')
        if values and values[1]==selected:
            product_tree.selection_set(item)
            product_tree.focus(item)
            product_tree.see(item)
            load_product_for_edit()
            return
    product_tree.selection_remove(product_tree.selection())
    refresh_product_action_state()
p_name.bind('<<ComboboxSelected>>',select_catalog_product)
p_stock=ttk.Entry(form,width=11)
p_cost=ttk.Entry(form,width=12)
for col,widget in enumerate((p_name,p_unit,p_stock,p_cost)):
    widget.grid(row=1,column=col,sticky='ew',padx=5)
for col,title in enumerate(('Selling rate per unit (₹)','HSN (optional)','GST (%)')):
    ttk.Label(form,text=title,foreground=MUTED,font=ui.font(14,'bold')).grid(
        row=2,column=col,sticky='w',padx=5,pady=(8,4))
p_rate=ttk.Entry(form,width=12)
p_hsn=ttk.Entry(form,width=10)
p_tax=ttk.Entry(form,width=8)
p_tax.insert(0,'0')
for col,widget in enumerate((p_rate,p_hsn,p_tax)):
    widget.grid(row=3,column=col,sticky='ew',padx=5)
# V64: Cost and selling price are independent fields. Make focus explicit and
# never auto-copy the purchase cost into the selling rate.
p_cost.configure(takefocus=True)
p_rate.configure(takefocus=True)
p_cost.bind('<Return>', lambda event: (p_rate.focus_set(), 'break')[1])
p_rate.bind('<Return>', lambda event: (p_hsn.focus_set(), 'break')[1])

# Daily price updates: changing a master rate never changes old invoice rates.
daily_box=ttk.LabelFrame(tabs['Products & Stock'],text='Today’s selling rate',padding=10)
daily_box.pack(fill='x',padx=8,pady=6)
daily_box.columnconfigure(0,weight=1)
daily_product=ttk.Combobox(daily_box,state='readonly',width=24)
daily_product.grid(row=0,column=0,padx=5,sticky='ew')
ttk.Label(daily_box,text='New rate per unit (₹)').grid(row=0,column=1,padx=5)
daily_price=ttk.Entry(daily_box,width=12);daily_price.grid(row=0,column=2,padx=5)
def update_daily_rate():
    try:
        pid=combo_id(daily_product.get());rate=num(daily_price.get())
        if not pid or rate<=0:raise ValueError('Select product and enter positive rate')
        with con:
            con.execute('UPDATE products SET rate=? WHERE id=?',(rate,pid))
            con.execute('INSERT INTO daily_rates(product_id,changed,rate) VALUES(?,?,?)',(pid,datetime.now().isoformat(timespec='seconds'),rate))
        refresh_all();messagebox.showinfo('Rate updated','New rate saved. Previous invoices remain unchanged.')
    except ValueError as ex:messagebox.showerror('Rate error',str(ex))
ttk.Button(daily_box,text='Save rate',command=update_daily_rate).grid(row=0,column=3,padx=5)


ttk.Label(f,text='Double-click stock, cost or selling rate to edit.',font=ui.font(15,'bold')).pack(fill='x',padx=14,pady=(8,0))
product_tree=table(f,('S.No','Product','Unit','Stock','Cost','Selling rate','HSN','GST %','Status'),
                   (48,202,56,97,81,105,66,62,80))
product_tree.configure(height=8)
for col in ('Stock','Cost','Selling rate','GST %'):
    product_tree.heading(col,anchor='e')
    product_tree.column(col,anchor='e')
product_display_id_map={}
def refresh_products():
    # Show parent and four variants in business order; database IDs are unchanged.
    # The serial number is visual only: actual database IDs are preserved for invoices.
    catalog_names=[name for name,unit in STOCK_CATALOG]
    db_rows=rows("SELECT id,name,unit,ROUND(stock,4),ROUND(cost,2),ROUND(rate,2),hsn,tax,CASE WHEN active=1 THEN 'Active' ELSE 'Inactive' END FROM products")
    by_name={str(r[1]):r for r in db_rows}
    display=[]
    product_display_id_map.clear()
    for serial,name in enumerate(catalog_names,1):
        record=by_name.get(name)
        if record is None:
            record=next((r for r in db_rows if r[1].casefold()==name.casefold()),None)
        if record is not None:
            product_display_id_map[serial]=int(record[0])
            display.append((serial,*record[1:]))
    fill(product_tree,display)
    if 'product_save_button' in globals():refresh_product_action_state()
def add_product():
    # Existing catalog entries are edited, never inserted twice.
    if selected_stock_product_id() is not None:
        return update_product()
    try:
        name=p_name.get().strip()
        if not name:raise ValueError('Product name required')
        existing=con.execute('SELECT id FROM products WHERE name=? COLLATE NOCASE',(name,)).fetchone()
        if existing:
            return messagebox.showinfo('Product already exists',
                f'{name} is already in the product list.\n\nSelect the product row and click Update Selected Product, or Adjust Stock to Entered Qty.\nDo not use Save Product for an existing product.')
        with con:
            product=con.execute('INSERT INTO products(name,unit,stock,cost,rate,hsn,tax) VALUES(?,?,?,?,?,?,?)',(name,p_unit.get().strip() or 'Nos',num(p_stock.get() or '0'),num(p_cost.get() or '0'),num(p_rate.get() or '0'),p_hsn.get().strip(),num(p_tax.get() or '0')))
            con.execute("INSERT INTO stock_register_baseline SELECT id,stock,datetime('now','localtime') FROM products WHERE id=?",(product.lastrowid,))
        p_name.set('')
        for e in (p_stock,p_cost,p_rate,p_hsn):e.delete(0,'end')
        refresh_all()
    except (ValueError,sqlite3.IntegrityError) as ex:messagebox.showerror('Product error',str(ex))
product_save_button=ttk.Button(form,text='Save product',command=add_product)
product_save_button.grid(row=3,column=3,sticky='ew',padx=5)
def refresh_product_action_state():
    selected_id=selected_stock_product_id()
    if selected_id is not None:
        locale.update(product_save_button,'Update product',command=update_product)
    else:
        locale.update(product_save_button,'Save product',command=add_product)

# Product master editing and auditable stock corrections.
def selected_stock_product_id():
    selected=product_tree.selection()
    if not selected:return None
    try:return product_display_id_map.get(int(product_tree.item(selected[0],'values')[0]))
    except (ValueError,IndexError):return None

loaded_stock=None
stock_conflict='Stock has changed. Select the product again to see the current stock.'
def load_product_for_edit(_=None):
    global loaded_stock
    pid=selected_stock_product_id()
    refresh_product_action_state()
    if pid is None:return
    r=con.execute('SELECT name,unit,stock,cost,rate,hsn,tax FROM products WHERE id=?',(pid,)).fetchone()
    if r:
        loaded_stock=(pid,float(r[2]))
        for widget in (p_unit,p_tax):widget.configure(state='normal')
        for widget,value in zip((p_name,p_unit,p_stock,p_cost,p_rate,p_hsn,p_tax),r):
            if widget is p_name:widget.set(str(value if value is not None else ''))
            else:widget.delete(0,'end');widget.insert(0,str(value if value is not None else ''))
        if r[0]=='Packing Bag':
            for widget,value in ((p_unit,'Nos'),(p_tax,'0')):
                widget.delete(0,'end');widget.insert(0,value)
                widget.configure(state='readonly')

def update_product():
    pid=selected_stock_product_id()
    if pid is None:return messagebox.showwarning('Select product','Select a product first.')
    try:
        name=p_name.get().strip()
        if not name:raise ValueError('Product name is required')
        current=con.execute('SELECT name,stock FROM products WHERE id=?',(pid,)).fetchone()
        if not current:return messagebox.showerror('Product not found','Refresh the product list.')
        if name.casefold()!=str(current[0]).casefold():
            raise ValueError('Selected product and product name do not match. Select the correct product row first.')
        cost=num(p_cost.get() or '0');rate=num(p_rate.get() or '0');tax=num(p_tax.get() or '0')
        entered_stock=num(p_stock.get() or '0')
        check_bag_count(current[0],entered_stock)
        if current[0]=='Packing Bag' and (name!=current[0] or p_unit.get()!='Nos' or tax!=0):
            raise ValueError('Packing Bag uses Nos and zero GST. Its name and unit are fixed.')
        if cost<0 or rate<0:raise ValueError('Purchase cost and selling rate cannot be negative')
        # A price edit is deliberate: changing purchase cost never recalculates selling rate.
        previous=con.execute('SELECT cost,rate FROM products WHERE id=?',(pid,)).fetchone()
        if previous and abs(rate-float(previous[1] or 0))>0.00001:
            if not messagebox.askyesno('Confirm selling price change',
                f'{name}\nSelling rate: {money(previous[1])} -> {money(rate)}\n'
                f'Purchase cost: {money(previous[0])} -> {money(cost)}\n\nSave these independent prices?'):
                return
        new_stock=round(entered_stock,4)
        old_stock=float(current[1] or 0)
        if loaded_stock and loaded_stock[0]==pid and old_stock!=loaded_stock[1]:
            return messagebox.showwarning('Stock changed',stock_conflict)
        difference=round(new_stock-old_stock,4)
        if tax>100:raise ValueError('GST % cannot exceed 100')
        if abs(difference)>0.000001:
            if not messagebox.askyesno('Confirm product stock update',
                f'{name}\nCurrent stock: {old_stock:g}\nEntered stock: {new_stock:g}\n'
                f'Change: {difference:+g}\n\n'
                'The entered quantity will REPLACE current stock, not add to it.\n'
                'A stock adjustment will be recorded. Continue?',icon='warning'):return
        now=datetime.now().isoformat(timespec='seconds')
        with con:
            changed=con.execute('UPDATE products SET name=?,unit=?,stock=?,cost=?,rate=?,hsn=?,tax=? WHERE id=? AND stock=?',
                (name,p_unit.get().strip() or 'Nos',new_stock,cost,rate,p_hsn.get().strip(),tax,pid,old_stock))
            if not changed.rowcount:raise ValueError(stock_conflict)
            if abs(difference)>0.000001:
                con.execute('INSERT INTO stock_adjustments(product_id,created,old_stock,new_stock,difference,reason) '
                    'VALUES(?,?,?,?,?,?)',(pid,now,old_stock,new_stock,difference,
                    'Product form stock update (absolute quantity)'))
        refresh_all()
        messagebox.showinfo('Updated',
            f'{name} saved.\nStock: {new_stock:g}\nCost: {money(cost)}\nSelling rate: {money(rate)}\n'
            'Any stock quantity change is recorded in Stock Adjustment History.')
    except (ValueError,sqlite3.Error) as ex:
        messagebox.showerror('Product update error',str(ex))

def adjust_stock():
    pid=selected_stock_product_id()
    if pid is None:return messagebox.showwarning('Select product','Select a product first.')
    try:
        new=num(p_stock.get());reason=stock_reason.get().strip()
        if not reason:raise ValueError('Enter a reason for stock correction')
        row=con.execute('SELECT name,stock FROM products WHERE id=?',(pid,)).fetchone()
        if not row:return
        check_bag_count(row[0],new)
        old=float(row[1]);diff=round(new-old,4)
        if loaded_stock and loaded_stock[0]==pid and old!=loaded_stock[1]:
            return messagebox.showwarning('Stock changed',stock_conflict)
        if abs(diff)<0.000001:return messagebox.showinfo('No change','New stock is same as existing stock.')
        if not messagebox.askyesno('Confirm stock adjustment',f'{row[0]}\nOld stock: {old:g}\nNew stock: {new:g}\nDifference: {diff:+g}\nReason: {reason}\n\nSave this stock correction?'):return
        with con:
            if not con.execute('UPDATE products SET stock=? WHERE id=? AND stock=?',(new,pid,old)).rowcount:
                raise ValueError(stock_conflict)
            con.execute('INSERT INTO stock_adjustments(product_id,created,old_stock,new_stock,difference,reason) VALUES(?,?,?,?,?,?)',(pid,datetime.now().isoformat(timespec='seconds'),old,new,diff,reason))
        refresh_all();messagebox.showinfo('Saved','Stock corrected and recorded in adjustment history.')
    except (ValueError,sqlite3.Error) as ex:messagebox.showerror('Stock error',str(ex))

def toggle_product_active():
    pid=selected_stock_product_id()
    if pid is None:return messagebox.showwarning('Select product','Select a product in the list first.')
    name,active=con.execute('SELECT name,active FROM products WHERE id=?',(pid,)).fetchone()
    if name=='Packing Bag' and active:
        return messagebox.showwarning('Packing bags','Packing Bag is a permanent stock item.')
    new=0 if active else 1
    verb='Deactivate' if active else 'Activate'
    if not messagebox.askyesno(verb+' product',f'{verb} {name}?\nHistorical invoices will remain unchanged.'):return
    with con:con.execute('UPDATE products SET active=? WHERE id=?',(new,pid))
    refresh_all()
    messagebox.showinfo('Saved',f'{name} is now '+('Active' if new else 'Inactive'))

def delete_product():
    pid=selected_stock_product_id()
    if pid is None:return messagebox.showwarning('Select product','Select a product first.')
    r=con.execute('SELECT name,stock FROM products WHERE id=?',(pid,)).fetchone()
    if not r:return
    if r[0]=='Packing Bag':
        return messagebox.showwarning('Packing bags','Packing Bag is a permanent stock item.')
    for table,col in [('invoice_items','product_id'),('purchases','product_id'),('daily_rates','product_id'),('stock_adjustments','product_id'),('stock_movement_log','product_id'),('bulk_product_reset_items','product_id')]:
        if con.execute(f'SELECT 1 FROM {table} WHERE {col}=? LIMIT 1',(pid,)).fetchone():
            return messagebox.showwarning('Product has history','Cannot delete a product with sales, purchases, rate history or stock adjustments. Edit it instead.')
    if abs(float(r[1]))>0.000001:return messagebox.showwarning('Stock remaining','Stock must be zero before deleting an unused product.')
    if not messagebox.askyesno('Delete product',f'Permanently delete unused product {r[0]}?'):return
    with con:
        con.execute('DELETE FROM stock_register_baseline WHERE product_id=?',(pid,))
        con.execute('DELETE FROM products WHERE id=?',(pid,))
    refresh_all()

product_tree.bind('<<TreeviewSelect>>',load_product_for_edit)
product_actions=ttk.Frame(form)
product_actions.grid(row=4,column=0,columnspan=4,sticky='ew',padx=5,pady=(10,0))
ttk.Label(product_actions,text='Adjustment reason').pack(side='left')
stock_reason=ttk.Entry(product_actions,width=10)
stock_reason.pack(side='left',expand=True,fill='x',padx=7)
ttk.Button(product_actions,text='Set stock',style='Soft.TButton',command=adjust_stock).pack(side='left')
ttk.Button(product_actions,text='Activate / deactivate',style='Soft.TButton',command=toggle_product_active).pack(side='left',padx=7)
ttk.Button(product_actions,text='Delete unused',style='Danger.TButton',command=delete_product).pack(side='left')
stock_history_frame=ttk.LabelFrame(f,text='Stock adjustments · latest 100',padding=8)
stock_history_frame.pack(side='bottom',fill='x',padx=8,pady=5)
stock_history_tree=ttk.Treeview(stock_history_frame,columns=('Date','Product','Old','New','Change','Reason'),show='headings',height=3)
for col,width in [('Date',161),('Product',145),('Old',80),('New',80),('Change',85),('Reason',205)]:
    anchor='e' if col in ('Old','New','Change') else 'w'
    stock_history_tree.heading(col,text=col,anchor=anchor)
    stock_history_tree.column(col,width=width,anchor=anchor)
stock_history_scroll=ttk.Scrollbar(stock_history_frame,orient='vertical',command=stock_history_tree.yview)
stock_history_tree.configure(yscrollcommand=stock_history_scroll.set)
stock_history_frame.columnconfigure(0,weight=1)
stock_history_tree.grid(row=0,column=0,sticky='ew')
stock_history_scroll.grid(row=0,column=1,sticky='ns')
def refresh_stock_history():
    fill(stock_history_tree,rows('SELECT a.created,p.name,ROUND(a.old_stock,4),ROUND(a.new_stock,4),ROUND(a.difference,4),a.reason FROM stock_adjustments a JOIN products p ON p.id=a.product_id ORDER BY a.id DESC LIMIT 100'))

def clear_stock_adjustment_history():
    count=con.execute('SELECT COUNT(*) FROM stock_adjustments').fetchone()[0]
    if count==0:
        messagebox.showinfo('Stock history','There is no stock adjustment history to clear.')
        return
    confirmed=messagebox.askyesno('Clear stock adjustment history',
        f'Permanently delete all {count} stock adjustment history records?\n\n'
        'This action cannot be undone. Current product stock, sales, purchases, '
        'and customer balances will NOT change.\n\n'
        'Please back up your database before continuing.')
    if not confirmed:return
    try:
        with con:con.execute('DELETE FROM stock_adjustments')
        refresh_stock_history()
        messagebox.showinfo('History cleared',f'{count} stock adjustment records deleted. Current stock is unchanged.')
    except sqlite3.Error as exc:
        messagebox.showerror('Clear history failed',str(exc))

stock_history_controls=ttk.Frame(stock_history_frame)
stock_history_controls.grid(row=1,column=0,columnspan=2,sticky='ew',pady=(8,0))
ttk.Button(stock_history_controls,text='Clear adjustment history',style='Danger.TButton',command=clear_stock_adjustment_history).pack(side='right')


# V54: Audited bulk reset; old invoices, purchases, payments and balances are untouched.
con.execute("""CREATE TABLE IF NOT EXISTS bulk_product_resets (
 id INTEGER PRIMARY KEY, created TEXT NOT NULL, backup_path TEXT NOT NULL,
 product_count INTEGER NOT NULL, reason TEXT NOT NULL)""")
con.execute("""CREATE TABLE IF NOT EXISTS bulk_product_reset_items (
 id INTEGER PRIMARY KEY, reset_id INTEGER NOT NULL, product_id INTEGER NOT NULL,
 product_name TEXT NOT NULL, old_stock REAL NOT NULL, old_cost REAL NOT NULL,
 old_rate REAL NOT NULL, new_stock REAL NOT NULL, new_cost REAL NOT NULL,
 new_rate REAL NOT NULL, FOREIGN KEY(reset_id) REFERENCES bulk_product_resets(id))""")
con.commit()

def reset_all_stock_and_price():
    version=con.execute('PRAGMA data_version').fetchone()
    product_rows=con.execute(
        'SELECT id,name,stock,cost,rate FROM products ORDER BY id').fetchall()
    if not product_rows:
        return messagebox.showinfo('Reset stock and price','No products found.')
    changed=[r for r in product_rows if any(abs(float(v or 0))>0.0000001 for v in r[2:])]
    if not changed:
        return messagebox.showinfo('Nothing to reset',
            'All product stock quantities, costs and selling rates are already zero.')
    if not messagebox.askyesno('RESET ALL STOCK & PRICE',
        f'This will set Stock, Purchase Cost and Selling Rate to ZERO for '
        f'{len(product_rows)} products ({len(changed)} with nonzero values).\n\n'
        'Historical invoices, purchases, customer balances and payments remain unchanged.\n'
        'A stock adjustment and reset audit record will be saved.\n\n'
        'Continue to final confirmation?',icon='warning'):
        return
    typed=simpledialog.askstring('Final reset confirmation',
        'Type RESET ALL to confirm clearing ALL current stock and prices.\n'
        'This action is not a normal Undo operation.',parent=root)
    if typed!='RESET ALL':
        return messagebox.showinfo('Cancelled','Reset cancelled. No values were changed.')
    backup_dir=DATA/'Backups'
    backup_path=None
    try:
        backup_dir.mkdir(parents=True,exist_ok=True)
        backup_path=backup_dir/('Before_All_Stock_Price_Reset_'+
            datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.db')
        # SQLite online backup includes the complete current database.
        verified_backup(backup_path)
        if not backup_path.is_file() or backup_path.stat().st_size==0:
            raise RuntimeError('Database backup was not created.')
        now=datetime.now().isoformat(timespec='seconds')
        with con:
            con.execute('BEGIN IMMEDIATE')
            if version!=con.execute('PRAGMA data_version').fetchone():
                raise ValueError(stock_conflict)
            cursor=con.execute(
                'INSERT INTO bulk_product_resets(created,backup_path,product_count,reason) '
                'VALUES(?,?,?,?)',
                (now,str(backup_path),len(product_rows),'Manual RESET ALL STOCK & PRICE'))
            reset_id=cursor.lastrowid
            for pid,name,stock,cost,rate in product_rows:
                old_stock=float(stock or 0);old_cost=float(cost or 0);old_rate=float(rate or 0)
                con.execute(
                    'INSERT INTO bulk_product_reset_items('
                    'reset_id,product_id,product_name,old_stock,old_cost,old_rate,'
                    'new_stock,new_cost,new_rate) VALUES(?,?,?,?,?,?,?,?,?)',
                    (reset_id,pid,name,old_stock,old_cost,old_rate,0,0,0))
                if abs(old_stock)>0.0000001:
                    con.execute(
                        'INSERT INTO stock_adjustments('
                        'product_id,created,old_stock,new_stock,difference,reason) '
                        'VALUES(?,?,?,?,?,?)',
                        (pid,now,old_stock,0,-old_stock,
                         f'Bulk reset #{reset_id}: RESET ALL STOCK & PRICE'))
                con.execute('UPDATE products SET stock=0,cost=0,rate=0 WHERE id=?',(pid,))
            # Movement IDs distinguish real purchases made in the very same
            # second as a reset, including products that were already zero.
            con.execute('INSERT INTO stock_reset_cutoffs SELECT ?,COALESCE(MAX(id),0) FROM stock_movement_log',(reset_id,))
        refresh_all()
        refresh_daily_stock_register()
        messagebox.showinfo('Reset completed',
            f'Stock, purchase cost and selling rate reset to 0 for '
            f'{len(product_rows)} products.\n\n'
            f'Existing invoices, purchases and customer payments were not deleted.\n'
            f'Backup: {backup_path}\n'
            f'Audit reset ID: {reset_id}')
    except Exception as exc:
        messagebox.showerror('Reset failed',
            f'Bulk reset did not complete: {exc}\n\n'
            f'Backup: {backup_path if backup_path else "Not created"}')

reset_all_frame=ttk.Frame(f)
reset_all_frame.pack(side='bottom',fill='x',padx=12,pady=(3,8))
ttk.Button(reset_all_frame,text='Reset all stock and prices',style='Danger.TButton',
    command=reset_all_stock_and_price).pack(side='left',padx=5)
ttk.Label(reset_all_frame,
    text='Sets all stock, costs and selling rates to zero. Requires a backup and typed confirmation.',
    foreground='#853B1A',wraplength=ui.px(460)).pack(side='left',padx=10)

# Purchases
f=tabs['Purchases']
stock_mode=ROLE in ('stock','all')
history_page=tabs.get('Purchase history',f)
accounts_page=tabs.get('Supplier accounts',f)
purchase_methods=('Cash','UPI','Bank Transfer','Card','Credit')
v74_cart=[]

def purchase_caption(parent,text,size=14,color=MUTED):
    return tk.Label(parent,text=text,bg=WHITE,fg=color,bd=0,padx=0,pady=0,
                    font=ui.font(size,'bold'),anchor='w')

def purchase_panel(parent):
    panel=Panel(parent,ui,padx=16,pady=13)
    panel.pack(fill='x',padx=ui.px(12),pady=ui.px(6))
    return panel.body

def purchase_field(label,widget,col,weight):
    row=widget.master
    row.columnconfigure(col,weight=weight)
    purchase_caption(row,label).grid(row=0,column=col,sticky='w',padx=5,pady=(0,6))
    widget.grid(row=1,column=col,sticky='ew',padx=5)
    return widget

def purchase_table(parent,columns,height,selection='browse'):
    box=tk.Frame(parent,bg=WHITE)
    box.pack(fill='x')
    tree=ttk.Treeview(box,columns=tuple(columns),show='headings',height=height,selectmode=selection)
    for col,width in columns.items():
        align='e' if col in ('Qty','Quantity','Unit cost','Total','Initial Paid','Amount','Paid','Balance',
                             'Purchase Total','Payments','Outstanding') else 'w'
        if col in ('Qty','Unit'):align='center'
        tree.heading(col,text=col,anchor=align)
        tree.column(col,width=width,anchor=align)
    scroll=ttk.Scrollbar(box,orient='vertical',command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right',fill='y')
    tree.pack(fill='x',expand=True)
    tree.tag_configure('alt',background='#F6F9F8')
    return tree

if stock_mode:
    form=purchase_panel(f)
    supplier=purchase_field('Supplier name',ttk.Combobox(form,width=13),0,4)
    purchase_method=purchase_field('Payment method',ChoiceBox(form,locale,state='readonly',
                                     values=purchase_methods,width=12),1,2)
    purchase_payment=tk.StringVar()
    purchase_paid=purchase_field('Paid now (₹)',ttk.Entry(form,width=9,textvariable=purchase_payment),2,2)
    Action(form,ui,'Pay in full',lambda:pay_purchase_total(),kind='soft',size=14,pad=10).grid(
        row=1,column=3,padx=5,sticky='ew')

    purchase_entry=purchase_panel(f)
    purchase_selected=tk.StringVar()
    purchase_quantity=tk.StringVar()
    purchase_price=tk.StringVar()
    purchase_product=purchase_field('Product',ttk.Combobox(purchase_entry,state='readonly',
                                      width=16,textvariable=purchase_selected),0,6)
    purchase_qty=purchase_field('Quantity',ttk.Entry(purchase_entry,width=6,textvariable=purchase_quantity),1,1)
    purchase_unit=purchase_caption(purchase_entry,'',15,INK)
    purchase_unit.grid(row=1,column=2,padx=3,sticky='w')
    purchase_cost=purchase_field('Unit cost',ttk.Entry(purchase_entry,width=8,textvariable=purchase_price),3,2)
    Action(purchase_entry,ui,'Add item',lambda:v74_add_line(),glyph='plus',size=14,pad=10).grid(
        row=1,column=4,padx=5,sticky='ew')
    def show_purchase_unit(*args):
        record=con.execute('SELECT unit FROM products WHERE id=?',(combo_id(purchase_selected.get()),)).fetchone()
        locale.update(purchase_unit,record[0] if record else '')
    purchase_selected.trace_add('write',show_purchase_unit)
    supplier.bind('<Return>',lambda e:purchase_product.focus_set())
    purchase_product.bind('<<ComboboxSelected>>',lambda e:purchase_qty.focus_set())
    purchase_qty.bind('<Return>',lambda e:purchase_cost.focus_set())
    purchase_cost.bind('<Return>',lambda e:v74_add_line())

    v74_cart_frame=purchase_panel(f)
    v74_actions=tk.Frame(v74_cart_frame,bg=WHITE)
    v74_actions.pack(fill='x',pady=(0,8))
    purchase_count=purchase_caption(v74_actions,'Items (0)',18,INK)
    purchase_count.pack(side='left')
    buy_bags_button=Action(v74_actions,ui,'Buy bags',lambda:open_bag_purchase(),kind='soft',
                           glyph='Packing Bags',size=14,height=34,pad=10)
    buy_bags_button.pack(side='left',padx=ui.px(12))
    Action(v74_actions,ui,'Remove item',lambda:v74_remove_line(),kind='soft',size=14,
           height=34,pad=10).pack(side='right')
    v74_cart_tree=purchase_table(v74_cart_frame,{'Product':196,'Qty':90,'Unit':65,'Unit cost':116,'Total':140},
                                 5,'extended')
    ui.scale_tables([v74_cart_tree])
    def fit_purchase_rows(event=None):
        available=tab_canvases['Purchases'].winfo_height()
        visible=min(8,max(2,(available-ui.px(415))//ui.px(39)))
        if int(v74_cart_tree['height'])!=visible:v74_cart_tree.configure(height=visible)
    tab_canvases['Purchases'].bind('<Configure>',fit_purchase_rows,add='+')
    ui.listen(fit_purchase_rows)
    tk.Frame(v74_cart_frame,bg=EDGE,height=1).pack(fill='x',pady=12)
    purchase_summary=tk.Frame(v74_cart_frame,bg=WHITE)
    purchase_summary.pack(fill='x')
    for col,heading in enumerate(('Purchase Total','Balance due')):
        purchase_summary.columnconfigure(col,weight=1,uniform='purchase')
        purchase_caption(purchase_summary,heading).grid(row=0,column=col,sticky='w')
    purchase_total_label=purchase_caption(purchase_summary,money(0),26,GREEN)
    purchase_total_label.grid(row=1,column=0,sticky='w')
    purchase_balance_label=purchase_caption(purchase_summary,money(0),23,INK)
    purchase_balance_label.grid(row=1,column=1,sticky='w')
    purchase_save=Action(purchase_summary,ui,'Save purchase',lambda:save_purchase_form(),glyph='save',height=46)
    purchase_save.grid(row=0,rowspan=2,column=2,sticky='e')

    v74_frame=purchase_panel(history_page)
    purchase_caption(v74_frame,'Grouped purchases',18,INK).pack(anchor='w',pady=(0,10))
    v74_group_tree=purchase_table(v74_frame,{'Purchase #':106,'Date':158,'Supplier':165,'Items':70,
                                           'Total':110,'Initial Paid':112,'Method':135},4)
    purchase_manage_tab=purchase_panel(history_page)
    purchase_caption(purchase_manage_tab,'Purchase items',18,INK).pack(anchor='w',pady=(0,10))
    purchase_tree=purchase_table(purchase_manage_tab,{'Date':158,'Supplier':138,'Product':176,
                                'Quantity':94,'Unit cost':90,'Amount':106,'Paid':106,'Balance':106},6,'extended')
else:
    form=ttk.LabelFrame(f,text='Record Supplier Purchase / Stock Inward',padding=10);form.pack(fill='x',padx=8,pady=8)
    supplier=entry(form,'Supplier name',0);purchase_product=ttk.Combobox(form,state='readonly',width=32);ttk.Label(form,text='Product').grid(row=0,column=2);purchase_product.grid(row=0,column=3,padx=5)
    purchase_qty=entry(form,'Quantity',1);purchase_cost=entry(form,'Unit cost',1,1)
    purchase_paid=entry(form,'Paid now (₹)',2)
    purchase_method=ChoiceBox(form,locale,state='readonly',values=purchase_methods,width=18)
    ttk.Label(form,text='Payment method').grid(row=2,column=2);purchase_method.grid(row=2,column=3,padx=5)
    v74_frame=ttk.LabelFrame(f,text='Multi-Product Purchase / Grouped History',padding=8)
    v74_frame.pack(fill='x',padx=8,pady=6)
    v74_group_tree=ttk.Treeview(v74_frame,columns=('Purchase #','Date','Supplier','Items','Total','Initial Paid'),show='headings',height=4,selectmode='browse')
    for _col,_width in [('Purchase #',90),('Date',155),('Supplier',170),('Items',75),('Total',145),('Initial Paid',145)]:
        v74_group_tree.heading(_col,text=_col);v74_group_tree.column(_col,width=_width)
    v74_group_tree.pack(fill='x')
    purchase_tree=table(f,('Date','Supplier','Product','Quantity','Unit cost','Amount','Paid','Balance'))
    v74_cart_frame=ttk.Frame(v74_frame);v74_cart_frame.pack(fill='x',pady=5)
    v74_cart_tree=ttk.Treeview(v74_cart_frame,columns=('Product','Qty','Unit cost','Total'),show='headings',height=3,selectmode='extended')
    for _col,_w in [('Product',230),('Qty',100),('Unit cost',110),('Total',130)]:
        v74_cart_tree.heading(_col,text=_col);v74_cart_tree.column(_col,width=_w)
    v74_cart_tree.pack(side='left',fill='x',expand=True)
purchase_method.set('Cash')

def purchase_sum(include_entry=False):
    total=sum(line_amount(q,c) for _,_,q,c in v74_cart)
    if include_entry and (purchase_quantity.get().strip() or purchase_price.get().strip()):
        total+=line_amount(num(purchase_quantity.get()),num(purchase_price.get()))
    return round(total,2)

def pay_purchase_total():
    try:
        total=purchase_sum(include_entry=True)
    except ValueError:
        return messagebox.showerror('Purchase error','Select product, positive quantity and valid cost',parent=root)
    purchase_payment.set(f'{total:.2f}')
    if purchase_method.get()=='Credit':purchase_method.set('Cash')

def show_purchase_totals(*args):
    # Save also includes a filled-in line, even if Add item hasn't been pressed.
    try:total=purchase_sum(include_entry=True)
    except ValueError:total=None
    try:paid=currency(purchase_payment.get() or 0)
    except ValueError:paid=None
    balance=round(total-paid,2) if total is not None and paid is not None else None
    width=(purchase_summary.winfo_width()-purchase_save.winfo_reqwidth())//2-ui.px(6)
    for widget,amount,size in ((purchase_total_label,total,26),(purchase_balance_label,balance,23)):
        label=money(amount) if amount is not None else '—'
        widget.configure(text=label,font=ui.fit(label,width,size,13))
    purchase_balance_label.configure(fg=INK if balance is not None and balance>=0 else '#A73420')

if stock_mode:
    for purchase_var in (purchase_quantity,purchase_price,purchase_payment):
        purchase_var.trace_add('write',show_purchase_totals)
    purchase_summary.bind('<Configure>',show_purchase_totals)

def v74_refresh_cart():
    v74_cart_tree.delete(*v74_cart_tree.get_children())
    if stock_mode:
        units=dict(con.execute('SELECT id,unit FROM products'))
        locale.update(purchase_count,f'Items ({len(v74_cart)})')
        show_purchase_totals()
    for index,(pid,name,qty,cost) in enumerate(v74_cart):
        amount=money(line_amount(qty,cost))
        values=(name,qty,cost,amount)
        if stock_mode:
            display_qty=int(qty) if float(qty).is_integer() else qty
            display_cost=money(cost) if round(cost,2)==cost else str(cost)
            values=(name,display_qty,units.get(pid,''),display_cost,amount)
        v74_cart_tree.insert('', 'end',iid=str(index),values=values,tags=('alt',) if index%2 else ())

def v74_add_line():
    try:
        pid=combo_id(purchase_product.get())
        try:qty=num(purchase_qty.get());cost=num(purchase_cost.get())
        except ValueError:raise ValueError('Select product, positive quantity and valid cost') from None
        if not pid or qty<=0 or cost<0:raise ValueError('Select product, positive quantity and valid cost')
        line_amount(qty,cost)
        product=con.execute('SELECT name FROM products WHERE id=? AND active=1',(pid,)).fetchone()
        if not product:raise ValueError('Choose a product')
        check_bag_count(product[0],qty)
        v74_cart.append((pid,product[0],qty,cost))
        purchase_qty.delete(0,'end');purchase_cost.delete(0,'end')
        v74_refresh_cart()
        if stock_mode:
            v74_cart_tree.see(str(len(v74_cart)-1))
            purchase_product.set('')
            purchase_product.focus_set()
        return True
    except (ValueError,TypeError,sqlite3.Error) as exc:
        messagebox.showerror('Add product',str(exc),parent=root)
        return False

def v74_remove_line():
    if stock_mode and not v74_cart_tree.selection():
        return messagebox.showinfo('Remove item','Select an item to remove.',parent=root)
    for idx in sorted((int(x) for x in v74_cart_tree.selection()),reverse=True):v74_cart.pop(idx)
    v74_refresh_cart()

def save_purchase_form():
    """A single save path handles both individual and staged multi-line purchases."""
    if purchase_qty.get().strip() or purchase_cost.get().strip():
        if not v74_add_line():return
    v74_save_group()

def v74_save_group():
    try:
        name=supplier.get().strip()
        if not name or not v74_cart:raise ValueError('Enter supplier and add at least one product')
        for _,product_name,qty,_ in v74_cart:check_bag_count(product_name,qty)
        paid=currency(purchase_paid.get() or '0')
        total=purchase_sum()
        if paid<0 or paid>total:raise ValueError('Initial payment must be between zero and purchase total')
        method=purchase_method.get() if paid else 'Credit'
        if stock_mode and paid and method not in purchase_methods[:-1]:
            raise ValueError('Choose a payment method for the paid amount.')
        if not messagebox.askyesno('Confirm Purchase',f'Supplier: {name}\nProducts: {len(v74_cart)}\nTotal: {money(total)}\nPaid: {money(paid)}\nSave as ONE grouped purchase?',parent=root):return
        backup=v66_backup()
        timestamp=datetime.now().isoformat(timespec='seconds')
        with con:
            cur=con.execute('INSERT INTO purchase_groups(supplier,created,note) VALUES(?,?,?)',(name,timestamp,method if stock_mode else 'V74 multi-product purchase'))
            group_id=cur.lastrowid
            # Distribute the single payment without overpaying an individual line.
            remaining=round(paid,2)
            for pid,product_name,qty,cost in v74_cart:
                if not con.execute(
                        'SELECT 1 FROM products WHERE id=? AND active=1 AND name=?',(pid,product_name)).fetchone():
                    raise ValueError('Choose a product')
                amount=line_amount(qty,cost)
                line_paid=min(remaining,amount)
                remaining=round(remaining-line_paid,2)
                line=con.execute('INSERT INTO purchases(created,supplier,product_id,qty,unit_cost,amount,paid,group_id) VALUES(?,?,?,?,?,?,?,?)',
                    (timestamp,name,pid,qty,cost,amount,line_paid,group_id))
                post_purchase_stock(line.lastrowid)
            v66_audit('purchase_group',group_id,'create',None,{'supplier':name,'items':v74_cart,'paid':paid,'method':method},backup)
        count=len(v74_cart)
        v74_cart.clear();v74_refresh_cart();purchase_paid.delete(0,'end')
        if stock_mode:
            supplier.set('')
            purchase_method.set('Cash')
        refresh_all()
        if stock_mode:
            messagebox.showinfo('Saved',f'Purchase saved; stock increased\nPurchase #: {group_id}\nTotal: {money(total)}',parent=root)
            supplier.focus_set()
        else:
            messagebox.showinfo('Saved',f'Purchase #{group_id} saved with {count} items. Backup saved.',parent=root)
    except (ValueError,TypeError,sqlite3.Error,OSError) as exc:messagebox.showerror('Save purchase',str(exc),parent=root)

def v74_refresh_groups():
    v74_group_tree.delete(*v74_group_tree.get_children())
    for gid,created,name,method,count,total,paid in con.execute('''SELECT g.id,g.created,g.supplier,g.note,COUNT(p.id),COALESCE(SUM(p.amount),0),COALESCE(SUM(p.paid),0)
        FROM purchase_groups g JOIN purchases p ON p.group_id=g.id
        GROUP BY g.id ORDER BY g.id DESC LIMIT 300'''):
        values=(gid,created,name,count,money(total),money(paid))
        if stock_mode:
            values=(gid,created[:16].replace('T',' '),name,count,money(total),money(paid),
                    locale.text(method) if method in purchase_methods else '—')
        v74_group_tree.insert('', 'end',iid=str(gid),values=values)

def v74_view_group(event=None):
    selection=v74_group_tree.selection()
    if not selection:return
    gid=int(selection[0]);details=con.execute('''SELECT pr.name,p.qty,p.unit_cost,p.amount FROM purchases p JOIN products pr ON pr.id=p.product_id
        WHERE p.group_id=? ORDER BY p.id''',(gid,)).fetchall()
    lines=[f'{name}: {qty:g} x Rs {cost:g} = {money(amount)}' for name,qty,cost,amount in details]
    messagebox.showinfo('Purchase #'+str(gid),'\n'.join(lines),parent=root)

if not stock_mode:
    v74_actions=ttk.Frame(v74_frame);v74_actions.pack(fill='x',pady=5)
    ttk.Button(v74_actions,text='ADD PRODUCT TO PURCHASE',command=v74_add_line).pack(side='left',padx=4)
    ttk.Button(v74_actions,text='REMOVE SELECTED ITEM',command=v74_remove_line).pack(side='left',padx=4)
    ttk.Button(v74_actions,text='SAVE ALL AS ONE PURCHASE',command=v74_save_group).pack(side='left',padx=4)
v74_group_tree.bind('<Double-1>',v74_view_group)

def supplier_purchase_allocations():
    """Read-only FIFO allocation of later supplier payments across purchase balances.

    Never rewrites initial purchase payments or supplier payment history. A payment
    beyond all open purchases is a supplier advance, available against future buys.
    """
    purchases=con.execute('SELECT id,supplier,amount,paid FROM purchases ORDER BY created,id').fetchall()
    later=dict(con.execute('SELECT supplier,COALESCE(SUM(amount),0) FROM supplier_payments GROUP BY supplier').fetchall())
    # V74 placed the entire group payment on line one. Carry forward the
    # excess when displaying those historical purchases without rewriting them.
    for _,name,total,initial in purchases:
        if initial>total:later[name]=round(later.get(name,0)+initial-total,2)
    allocated={}
    for purchase_id,name,total,initial in purchases:
        due=max(0.0,round(float(total)-float(initial),2))
        remaining=max(0.0,float(later.get(name,0)))
        used=min(due,remaining)
        later[name]=round(remaining-used,2)
        allocated[purchase_id]=(round(min(initial,total)+used,2),round(due-used,2))
    return allocated

def refresh_purchases():
    v74_refresh_groups()
    allocations=supplier_purchase_allocations()
    purchase_tree.delete(*purchase_tree.get_children())
    records=con.execute('SELECT p.id,p.created,p.supplier,pr.name,p.qty,p.unit_cost,p.amount,p.paid FROM purchases p JOIN products pr ON pr.id=p.product_id ORDER BY p.id DESC LIMIT 500').fetchall()
    for purchase_id,created,name,product,qty,cost,total,initial in records:
        paid,balance=allocations.get(purchase_id,(float(initial),round(float(total)-float(initial),2)))
        if stock_mode:created=created[:16].replace('T',' ')
        purchase_tree.insert('', 'end',iid=str(purchase_id),values=(created,name,product,qty,cost,money(total),money(paid),money(balance)))
def add_purchase():
    try:
        pid=combo_id(purchase_product.get());qty=num(purchase_qty.get());cost=num(purchase_cost.get());paid=currency(purchase_paid.get() or '0')
        if not pid or qty<=0:raise ValueError('Choose a product and enter a positive quantity.')
        amount=line_amount(qty,cost)
        if paid>amount:raise ValueError('Paid amount cannot exceed purchase total')
        if not supplier.get().strip():raise ValueError('Supplier name is required')
        with con:
            purchase=con.execute('INSERT INTO purchases(created,supplier,product_id,qty,unit_cost,amount,paid) VALUES(?,?,?,?,?,?,?)',(datetime.now().isoformat(timespec='seconds'),supplier.get().strip(),pid,qty,cost,amount,paid))
            post_purchase_stock(purchase.lastrowid)
        for field in (purchase_qty,purchase_cost,purchase_paid):field.delete(0,'end')
        refresh_all();messagebox.showinfo('Saved','Purchase saved; stock increased')
    except (ValueError,sqlite3.Error) as ex:messagebox.showerror('Purchase error',str(ex))
if not stock_mode:
    ttk.Button(form,text='Save Purchase / Add Stock',command=add_purchase).grid(row=3,column=0,columnspan=4,pady=8)

# Supplier-wise accounts and payments (separate from customer receivables).
if stock_mode:
    supplier_frame=purchase_panel(accounts_page)
    supplier_filter_row=tk.Frame(supplier_frame,bg=WHITE)
    supplier_filter_row.pack(fill='x',pady=(0,10))
    purchase_caption(supplier_filter_row,'Find supplier').pack(side='left',padx=(0,8))
    supplier_tree=purchase_table(supplier_frame,{'Supplier':230,'Purchase Total':184,
                                 'Payments':160,'Outstanding':178},5)
    supplier_controls=tk.Frame(supplier_frame,bg=WHITE)
    supplier_controls.pack(fill='x',pady=(12,0))
    supplier_choice=purchase_field('Supplier',ttk.Combobox(supplier_controls,state='readonly',width=14),0,4)
    supplier_payment_amount=purchase_field('Payment ₹',ttk.Entry(supplier_controls,width=9),1,2)
    supplier_payment_method=purchase_field('Mode',ChoiceBox(supplier_controls,locale,state='readonly',
                                           values=purchase_methods[:-1],width=13),2,2)
else:
    supplier_frame=ttk.LabelFrame(f,text='Supplier Accounts / Outstanding Payments',padding=8)
    supplier_frame.pack(side='bottom',fill='x',padx=8,pady=5)
    supplier_tree=ttk.Treeview(supplier_frame,columns=('Supplier','Purchase Total','Payments','Outstanding'),show='headings',height=4)
    for c in ('Supplier','Purchase Total','Payments','Outstanding'):
        supplier_tree.heading(c,text=c);supplier_tree.column(c,width=190)
    supplier_tree.pack(fill='x')
    supplier_controls=ttk.Frame(supplier_frame);supplier_controls.pack(fill='x',pady=5)
    ttk.Label(supplier_controls,text='Supplier').pack(side='left')
    supplier_choice=ttk.Combobox(supplier_controls,state='readonly',width=28);supplier_choice.pack(side='left',padx=5)
    ttk.Label(supplier_controls,text='Payment ₹').pack(side='left')
    supplier_payment_amount=ttk.Entry(supplier_controls,width=12);supplier_payment_amount.pack(side='left',padx=5)
    ttk.Label(supplier_controls,text='Mode').pack(side='left')
    supplier_payment_method=ChoiceBox(supplier_controls,locale,state='readonly',values=purchase_methods[:-1],width=15)
    supplier_payment_method.pack(side='left',padx=5)
    supplier_filter_row=ttk.Frame(supplier_frame)
    supplier_filter_row.pack(fill='x',before=supplier_tree,pady=(0,5))
    ttk.Label(supplier_filter_row,text='Find supplier').pack(side='left',padx=(0,8))
supplier_payment_method.set('Cash')
supplier_search_var=tk.StringVar()
supplier_search_box=ttk.Entry(supplier_filter_row,textvariable=supplier_search_var,width=26)
supplier_search_box.pack(side='left',padx=3)
supplier_show_all=tk.BooleanVar(value=False)
ttk.Checkbutton(supplier_filter_row,text='Show settled accounts',variable=supplier_show_all,command=lambda:refresh_supplier_accounts()).pack(side='left',padx=10)
if not stock_mode:
    ttk.Label(supplier_filter_row,text='Double-click a purchase row to edit',foreground=GREEN).pack(side='right')
def refresh_supplier_accounts():
    suppliers=rows('SELECT supplier FROM purchases UNION SELECT supplier FROM supplier_payments ORDER BY supplier COLLATE NOCASE')
    supplier_choice['values']=[r[0] for r in suppliers if r[0] and r[0].strip()]
    if stock_mode:supplier['values']=supplier_choice['values']
    supplier_tree.delete(*supplier_tree.get_children())
    query=supplier_search_var.get().strip().casefold()
    for (name,) in suppliers:
        if not name or not name.strip() or query not in name.casefold():continue
        total=float(con.execute('SELECT COALESCE(SUM(amount),0) FROM purchases WHERE supplier=?',(name,)).fetchone()[0])
        paid=float(con.execute('SELECT COALESCE(SUM(paid),0) FROM purchases WHERE supplier=?',(name,)).fetchone()[0])
        paid+=float(con.execute('SELECT COALESCE(SUM(amount),0) FROM supplier_payments WHERE supplier=?',(name,)).fetchone()[0])
        balance=round(total-paid,2)
        if not supplier_show_all.get() and abs(balance)<0.005:continue
        supplier_tree.insert('', 'end',values=(name,money(total),money(paid),money(balance)))
supplier_search_var.trace_add('write',lambda *_:refresh_supplier_accounts())
def select_supplier(_=None):
    selection=supplier_tree.selection()
    if selection:supplier_choice.set(supplier_tree.item(selection[0],'values')[0])
supplier_tree.bind('<<TreeviewSelect>>',select_supplier)
def save_supplier_payment():
    try:
        name=supplier_choice.get().strip();amount=currency(supplier_payment_amount.get())
        if not name or amount<=0:raise ValueError('Select supplier and enter positive payment')
        total=con.execute('SELECT COALESCE(SUM(amount-paid),0) FROM purchases WHERE supplier=?',(name,)).fetchone()[0]
        prior=con.execute('SELECT COALESCE(SUM(amount),0) FROM supplier_payments WHERE supplier=?',(name,)).fetchone()[0]
        if amount>round(total-prior,2)+0.001:
            extra=round(amount-max(total-prior,0),2)
            if not messagebox.askyesno('Supplier advance',f'Payment exceeds pending.\nExtra Rs {extra:,.2f} will be saved as SUPPLIER ADVANCE.\nContinue?',parent=root):return
        with con:con.execute('INSERT INTO supplier_payments(supplier,created,amount,method) VALUES(?,?,?,?)',(name,datetime.now().isoformat(timespec='seconds'),amount,supplier_payment_method.get()))
        supplier_payment_amount.delete(0,'end');refresh_all();messagebox.showinfo('Saved','Supplier payment recorded; all linked balances refreshed')
    except (ValueError,sqlite3.Error) as ex:messagebox.showerror('Supplier payment',str(ex))
if stock_mode:
    Action(supplier_controls,ui,'Record Supplier Payment',save_supplier_payment,
           glyph='save',size=14,pad=10).grid(row=1,column=3,padx=5,sticky='ew')
else:
    ttk.Button(supplier_controls,text='Record Supplier Payment',command=save_supplier_payment).pack(side='left',padx=8)


# V66 Supplier ledger: edits are transactional, backed up and audited.
# In Stock the same purchase rows support both history and editing via their stable IDs.
if stock_mode:
    purchase_manage_tree=purchase_tree
    payment_manage_tab=purchase_panel(accounts_page)
    purchase_caption(payment_manage_tab,'Supplier Payment History / Edit',18,INK).pack(anchor='w',pady=(0,10))
    payment_manage_tree=purchase_table(payment_manage_tab,{'ID':60,'Date':158,'Supplier':190,
                                      'Amount':116,'Method':135,'Reference':175},5)

else:
    management=ttk.LabelFrame(f,text='V66 | EDIT / DELETE PURCHASES & SUPPLIER PAYMENTS',padding=7)
    management.pack(side='bottom',fill='x',padx=8,pady=5)
    management_tabs=ttk.Notebook(management)
    management_tabs.pack(fill='x')
    purchase_manage_tab=ttk.Frame(management_tabs)
    payment_manage_tab=ttk.Frame(management_tabs)
    management_tabs.add(purchase_manage_tab,text='Purchase History / Edit')
    management_tabs.add(payment_manage_tab,text='Supplier Payment History / Edit')
    purchase_manage_tree=ttk.Treeview(purchase_manage_tab,columns=('ID','Date','Supplier','Product','Qty','Cost','Total','Paid'),show='headings',height=5,selectmode='extended')
    for col,w in [('ID',50),('Date',145),('Supplier',150),('Product',175),('Qty',80),('Cost',80),('Total',100),('Paid',100)]:
        purchase_manage_tree.heading(col,text=col);purchase_manage_tree.column(col,width=w)
    purchase_manage_tree.pack(fill='x')
    payment_manage_tree=ttk.Treeview(payment_manage_tab,columns=('ID','Date','Supplier','Amount','Method','Reference'),show='headings',height=5,selectmode='browse')
    for col,w in [('ID',50),('Date',145),('Supplier',180),('Amount',110),('Method',100),('Reference',170)]:
        payment_manage_tree.heading(col,text=col);payment_manage_tree.column(col,width=w)
    payment_manage_tree.pack(fill='x')

def v74_merge_selected():
    try:
        ids=sorted({int(x) for x in purchase_manage_tree.selection()})
        if len(ids)<2:raise ValueError('Ctrl+Click or Shift+Click at least two purchase rows')
        records=con.execute('SELECT id,created,supplier,group_id,amount,paid FROM purchases WHERE id IN ('+','.join('?'*len(ids))+')',ids).fetchall()
        if len(records)!=len(ids):raise ValueError('One or more purchase rows no longer exist')
        suppliers={r[2] for r in records}
        if len(suppliers)!=1:raise ValueError('Only purchases from the SAME supplier can be merged')
        # Reject partial selection of an existing group; it would split a purchase unexpectedly.
        for gid in {r[3] for r in records if r[3] is not None}:
            all_ids={r[0] for r in con.execute('SELECT id FROM purchases WHERE group_id=?',(gid,))}
            if not all_ids.issubset(set(ids)):raise ValueError('Select ALL items belonging to grouped purchase #'+str(gid))
        name=records[0][2];total=sum(float(r[4]) for r in records);paid=sum(float(r[5]) for r in records)
        if not messagebox.askyesno('Merge Purchases',f'Merge {len(ids)} selected product rows for {name}?\nTotal: {money(total)}\nInitial paid: {money(paid)}\n\nStock and payments will NOT be added again.\nA backup and audit record will be created.',parent=root):return
        backup=v66_backup()
        with con:
            created=min(r[1] for r in records)
            gid=con.execute('INSERT INTO purchase_groups(supplier,created,note) VALUES(?,?,?)',(name,created,'V74 merged historical purchases')).lastrowid
            con.execute('UPDATE purchases SET group_id=? WHERE id IN ('+','.join('?'*len(ids))+')',(gid,*ids))
            v66_audit('purchase_group',gid,'merge',{'purchase_ids':ids}, {'supplier':name,'total':total,'initial_paid':paid},backup)
        refresh_all();v66_refresh_management()
        messagebox.showinfo('Merged',f'Purchase #{gid} created. No stock or payment amounts changed.',parent=root)
    except (ValueError,sqlite3.Error) as exc:messagebox.showerror('Merge Purchases',str(exc),parent=root)

if not stock_mode:
    ttk.Button(purchase_manage_tab,text='MERGE SELECTED PURCHASES (SAME SUPPLIER)',command=v74_merge_selected).pack(anchor='w',pady=6)

def v66_refresh_management():
    if not stock_mode:
        purchase_manage_tree.delete(*purchase_manage_tree.get_children())
        allocations=supplier_purchase_allocations()
        for record in con.execute('SELECT p.id,p.created,p.supplier,pr.name,p.qty,p.unit_cost,p.amount,p.paid FROM purchases p JOIN products pr ON pr.id=p.product_id ORDER BY p.id DESC LIMIT 300'):
            effective_paid=allocations.get(record[0],(float(record[7]),0))[0]
            purchase_manage_tree.insert('', 'end',iid=str(record[0]),values=(*record[:7],effective_paid))
    payment_manage_tree.delete(*payment_manage_tree.get_children())
    for record in con.execute('SELECT id,created,supplier,amount,method,reference FROM supplier_payments ORDER BY id DESC LIMIT 300'):
        if stock_mode:record=(record[0],record[1][:16].replace('T',' '),record[2],money(record[3]),locale.text(record[4]),record[5])
        payment_manage_tree.insert('', 'end',iid=str(record[0]),values=record)

def v66_backup():
    folder=DATA/'supplier_edit_backups';folder.mkdir(parents=True,exist_ok=True)
    path=folder/('supplier_before_edit_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.db')
    return str(verified_backup(path))

def v66_selected(tree):
    selected=tree.selection()
    if not selected:raise ValueError('Select a record from the history table first')
    return int(selected[0])

def v66_prompt_number(title,label,initial):
    val=simpledialog.askstring(title,label,initialvalue=str(initial),parent=root)
    if val is None:return None
    result=float(val)
    if not (0<=result<1e12):raise ValueError('Enter a valid finite non-negative amount')
    return round(result,4)

def v66_audit(kind,record_id,action,before,after,backup_path):
    con.execute('INSERT INTO supplier_change_audit(created,kind,source_id,action,before_json,after_json,backup_path) VALUES(?,?,?,?,?,?,?)',
        (datetime.now().isoformat(timespec='seconds'),kind,record_id,action,json.dumps(before),json.dumps(after),backup_path))

def v66_supplier_due(name,excluding_purchase=None,excluding_payment=None):
    q='SELECT COALESCE(SUM(amount-paid),0) FROM purchases WHERE supplier=?'
    args=[name]
    if excluding_purchase is not None:q+=' AND id<>?';args.append(excluding_purchase)
    due=float(con.execute(q,args).fetchone()[0])
    q='SELECT COALESCE(SUM(amount),0) FROM supplier_payments WHERE supplier=?';args=[name]
    if excluding_payment is not None:q+=' AND id<>?';args.append(excluding_payment)
    return round(due-float(con.execute(q,args).fetchone()[0]),2)

def check_purchase_snapshot(record):
    # The operator may leave an edit dialog open while another window is
    # saving a correction. Re-check under the write lock before applying it.
    con.execute('BEGIN IMMEDIATE')
    current=con.execute('''SELECT id,created,supplier,product_id,qty,unit_cost,amount,paid,group_id
        FROM purchases WHERE id=?''',(record[0],)).fetchone()
    if current!=record:
        raise ValueError('This purchase changed. Refresh the list before editing it again.')

def v66_purchase_action(action):
    try:
        pid=v66_selected(purchase_manage_tree)
        before=con.execute('SELECT id,created,supplier,product_id,qty,unit_cost,amount,paid,group_id FROM purchases WHERE id=?',(pid,)).fetchone()
        if not before:raise ValueError('Purchase not found')
        product_id=before[3];old_qty=float(before[4]);old_paid=float(before[7]);name=before[2]
        if action=='edit':
            new_qty=v66_prompt_number('Edit purchase','Purchase quantity',old_qty)
            if new_qty is None:return
            if new_qty<=0:raise ValueError('Quantity must be greater than zero')
            check_bag_count(con.execute('SELECT name FROM products WHERE id=?',(product_id,)).fetchone()[0],new_qty)
            new_cost=v66_prompt_number('Edit purchase','Unit purchase cost',before[5])
            if new_cost is None:return
            new_paid=v66_prompt_number('Edit purchase','Initially paid amount',old_paid)
            if new_paid is None:return
            new_name=simpledialog.askstring('Edit purchase','Supplier name',initialvalue=name,parent=root)
            if new_name is None:return
            new_name=new_name.strip()
            if not new_name:raise ValueError('Supplier name required')
            if before[8] is not None and new_name!=name:
                raise ValueError('A grouped purchase must retain its original supplier.')
            new_total=line_amount(new_qty,new_cost)
            new_paid=currency(new_paid)
            if new_paid>new_total+.001:raise ValueError('Paid amount exceeds purchase total')
            after=(pid,before[1],new_name,product_id,new_qty,new_cost,new_total,new_paid)
            if new_name==name:
                # Exclude the edited purchase, then validate the entire supplier account.
                if v66_supplier_due(name,excluding_purchase=pid)+new_total-new_paid < -.001:
                    raise ValueError('Edit would overpay supplier. Correct later supplier payments first.')
            else:
                if v66_supplier_due(name,excluding_purchase=pid)<-.001:
                    raise ValueError('Original supplier has payments against this purchase. Reconcile payments first.')
                if v66_supplier_due(new_name)+new_total-new_paid<-.001:
                    raise ValueError('New supplier would have negative outstanding')
        else:
            after=None
            if v66_supplier_due(name,excluding_purchase=pid)<-.001:
                raise ValueError('Cannot delete: supplier payments exceed remaining purchases. Edit/delete payments first.')
        stock=float(con.execute('SELECT stock FROM products WHERE id=?',(product_id,)).fetchone()[0])
        delta=(float(after[4])-old_qty) if after else -old_qty
        if stock+delta<-.00001:
            raise ValueError('Not enough current stock to reverse this purchase. Review sales/stock first.')
        if not messagebox.askyesno('Confirm '+action,'This changes purchase totals and stock. A database backup and audit record will be saved. Continue?',parent=root):return
        backup_path=v66_backup()
        with con:
            check_purchase_snapshot(before)
            stock=float(con.execute('SELECT stock FROM products WHERE id=?',(product_id,)).fetchone()[0])
            if after:
                con.execute('UPDATE purchases SET supplier=?,qty=?,unit_cost=?,amount=?,paid=? WHERE id=?',(after[2],after[4],after[5],after[6],after[7],pid))
            else:con.execute('DELETE FROM purchases WHERE id=?',(pid,))
            revise_purchase_stock(before,after)
            if abs(delta)>0.000001:
                con.execute('INSERT INTO stock_adjustments(product_id,created,old_stock,new_stock,difference,reason) VALUES(?,?,?,?,?,?)',
                    (product_id,datetime.now().isoformat(timespec='seconds'),stock,stock+delta,delta,'V66 supplier purchase '+action+' #'+str(pid)))
            v66_audit('purchase',pid,action,before,after,backup_path)
        refresh_all();v66_refresh_management()
        messagebox.showinfo('Saved','Purchase '+action+' completed. Backup and audit saved.',parent=root)
    except (ValueError,sqlite3.Error,OSError) as ex:messagebox.showerror('Purchase '+action,str(ex),parent=root)

# V67: Double-click a purchase in the main purchase list or management history.
def v67_edit_purchase(purchase_id):
    try:
        before=con.execute('SELECT id,created,supplier,product_id,qty,unit_cost,amount,paid,group_id FROM purchases WHERE id=?',(purchase_id,)).fetchone()
        if not before:raise ValueError('Purchase record no longer exists')
        dlg=tk.Toplevel(root);dlg.title('Edit Purchase #'+str(purchase_id));dlg.transient(root);dlg.grab_set();dlg.resizable(False,False)
        frame=ttk.Frame(dlg,padding=18);frame.pack(fill='both',expand=True)
        fields={}
        for r,(key,label,value) in enumerate([('created','Purchase date/time',before[1]),('supplier','Supplier name',before[2]),('qty','Quantity',before[4]),('cost','Unit cost',before[5]),('paid','Initially paid',before[7])]):
            ttk.Label(frame,text=label).grid(row=r,column=0,sticky='w',padx=6,pady=7)
            e=ttk.Entry(frame,width=35);e.insert(0,str(value));e.grid(row=r,column=1,sticky='ew',padx=6,pady=7);fields[key]=e
        ttk.Label(frame,text='Product').grid(row=5,column=0,sticky='w',padx=6,pady=7)
        products=con.execute('SELECT id,name FROM products ORDER BY name').fetchall()
        product_cb=ttk.Combobox(frame,state='readonly',width=33,values=[str(i)+' | '+name for i,name in products]);product_cb.grid(row=5,column=1,padx=6,pady=7)
        for i,name in products:
            if i==before[3]:product_cb.set(str(i)+' | '+name);break
        ttk.Label(frame,text='Later supplier payments are preserved.\nStock changes are validated before saving.',foreground='#8B4513').grid(row=6,column=0,columnspan=2,pady=8)
        def save():
            try:
                new_date=fields['created'].get().strip()
                parsed=datetime.fromisoformat(new_date)
                if parsed.date()>datetime.now().date():raise ValueError('A purchase date cannot be in the future.')
                new_date=parsed.isoformat(timespec='seconds')
                new_name=fields['supplier'].get().strip()
                if not new_name:raise ValueError('Supplier name is required')
                new_product=combo_id(product_cb.get())
                if not new_product:raise ValueError('Select a product')
                new_qty=num(fields['qty'].get());new_cost=num(fields['cost'].get());new_paid=currency(fields['paid'].get())
                if new_qty<=0:raise ValueError('Quantity must be positive')
                check_bag_count(product_cb.get().partition(' | ')[2],new_qty)
                total=line_amount(new_qty,new_cost)
                if new_paid>total+.001:raise ValueError('Initial payment exceeds purchase total')
                old_name=before[2]
                if before[8] is not None and new_name!=old_name:
                    raise ValueError('A grouped purchase must retain its original supplier.')
                if old_name==new_name:
                    if v66_supplier_due(old_name,excluding_purchase=purchase_id)+total-new_paid<-.001:
                        raise ValueError('Supplier payments would exceed remaining purchases')
                else:
                    if v66_supplier_due(old_name,excluding_purchase=purchase_id)<-.001:
                        raise ValueError('Old supplier has later payments; reconcile these first')
                    if v66_supplier_due(new_name)+total-new_paid<-.001:
                        raise ValueError('New supplier balance would become negative')
                old_product=before[3];old_qty=float(before[4])
                deltas=({old_product:new_qty-old_qty} if old_product==new_product else {old_product:-old_qty,new_product:new_qty})
                stocks={}
                for product_id,delta in deltas.items():
                    record=con.execute('SELECT stock FROM products WHERE id=?',(product_id,)).fetchone()
                    if not record:raise ValueError('Product no longer exists')
                    stocks[product_id]=float(record[0])
                    if stocks[product_id]+delta<-.00001:raise ValueError('Not enough stock to reverse the original purchase. Review sales first.')
                after=(purchase_id,new_date,new_name,new_product,new_qty,new_cost,total,new_paid)
                if not messagebox.askyesno('Confirm Purchase Update','Update purchase #'+str(purchase_id)+' and linked stock, supplier balance and reports?\nA database backup and audit record will be saved.',parent=dlg):return
                backup=v66_backup()
                with con:
                    check_purchase_snapshot(before)
                    for product_id in deltas:
                        stocks[product_id]=float(con.execute('SELECT stock FROM products WHERE id=?',(product_id,)).fetchone()[0])
                    con.execute('UPDATE purchases SET created=?,supplier=?,product_id=?,qty=?,unit_cost=?,amount=?,paid=? WHERE id=?',(*after[1:],purchase_id))
                    revise_purchase_stock(before,after)
                    for product_id,delta in deltas.items():
                        if abs(delta)<.000001:continue
                        con.execute('INSERT INTO stock_adjustments(product_id,created,old_stock,new_stock,difference,reason) VALUES(?,?,?,?,?,?)',(product_id,datetime.now().isoformat(timespec='seconds'),stocks[product_id],stocks[product_id]+delta,delta,'V67 edit purchase #'+str(purchase_id)))
                    v66_audit('purchase',purchase_id,'double_click_edit',before,after,backup)
                dlg.destroy();refresh_all();messagebox.showinfo('Updated','Purchase and linked records updated. Backup and audit saved.',parent=root)
            except (ValueError,OverflowError,sqlite3.Error,OSError) as ex:messagebox.showerror('Cannot Update Purchase',str(ex),parent=dlg)
        buttons=ttk.Frame(frame);buttons.grid(row=7,column=0,columnspan=2,pady=10)
        ttk.Button(buttons,text='SAVE & UPDATE ALL',command=save).pack(side='left',padx=8)
        ttk.Button(buttons,text='CANCEL',command=dlg.destroy).pack(side='left',padx=8)
        dlg.bind('<Escape>',lambda e:dlg.destroy())
        locale.walk(dlg)
    except (ValueError,sqlite3.Error) as ex:messagebox.showerror('Edit Purchase',str(ex),parent=root)

def v67_main_purchase_double_click(event):
    item=purchase_tree.identify_row(event.y)
    if not item:return
    # Stable purchase ID is stored as the tree item identifier.
    v67_edit_purchase(int(item))

def v67_management_purchase_double_click(event):
    item=purchase_manage_tree.identify_row(event.y)
    if item:v67_edit_purchase(int(item))

purchase_tree.bind('<Double-1>',v67_main_purchase_double_click)
purchase_manage_tree.bind('<Double-1>',v67_management_purchase_double_click)

def v66_payment_action(action):
    try:
        pid=v66_selected(payment_manage_tree)
        before=con.execute('SELECT id,supplier,created,amount,method,reference FROM supplier_payments WHERE id=?',(pid,)).fetchone()
        if not before:raise ValueError('Payment not found')
        if action=='edit':
            amount=v66_prompt_number('Edit supplier payment','Payment amount',before[3])
            if amount is None:return
            amount=currency(amount)
            if amount<=0:raise ValueError('Payment must be positive')
            method=simpledialog.askstring('Edit supplier payment','Payment method (Cash / UPI / Bank Transfer / Card)',initialvalue=before[4],parent=root)
            if method is None:return
            reference=simpledialog.askstring('Edit supplier payment','Reference / Notes',initialvalue=before[5] or '',parent=root)
            if reference is None:return
            if amount>v66_supplier_due(before[1],excluding_payment=pid)+.001:
                extra=round(amount-max(v66_supplier_due(before[1],excluding_payment=pid),0),2)
                if not messagebox.askyesno('Supplier advance',f'This edit creates supplier advance Rs {extra:,.2f}. Continue?',parent=root):return
            after=(pid,before[1],before[2],amount,method.strip() or 'Cash',reference.strip())
        else:after=None
        if not messagebox.askyesno('Confirm '+action,'A backup and audit history will be saved. Continue?',parent=root):return
        backup_path=v66_backup()
        with con:
            if after:con.execute('UPDATE supplier_payments SET amount=?,method=?,reference=? WHERE id=?',(after[3],after[4],after[5],pid))
            else:con.execute('DELETE FROM supplier_payments WHERE id=?',(pid,))
            v66_audit('supplier_payment',pid,action,before,after,backup_path)
        refresh_all();v66_refresh_management()
        messagebox.showinfo('Saved','Supplier payment '+action+' completed.',parent=root)
    except (ValueError,sqlite3.Error) as ex:messagebox.showerror('Supplier payment '+action,str(ex),parent=root)

if stock_mode:
    def purchase_commands(parent,commands):
        group=tk.Frame(parent,bg=WHITE)
        group.pack(fill='x',pady=(10,0))
        for label,fn,kind in commands:
            Action(group,ui,label,fn,kind=kind,pad=10,height=35,size=14).pack(side='left',padx=4)
    purchase_commands(purchase_manage_tab,[
        ('Edit purchase',lambda:v66_purchase_action('edit'),'soft'),
        ('Merge Purchases',v74_merge_selected,'line'),
        ('Delete purchase',lambda:v66_purchase_action('delete'),'danger'),
        ('RESET SELECTION',lambda:purchase_tree.selection_remove(purchase_tree.selection()),'line')])
    purchase_commands(payment_manage_tab,[
        ('Edit supplier payment',lambda:v66_payment_action('edit'),'soft'),
        ('Delete payment',lambda:v66_payment_action('delete'),'danger'),
        ('RESET SELECTION',lambda:payment_manage_tree.selection_remove(payment_manage_tree.selection()),'line'),
        ('REFRESH HISTORY',v66_refresh_management,'line')])
else:
    purchase_buttons=ttk.Frame(purchase_manage_tab);purchase_buttons.pack(fill='x',pady=4)
    ttk.Button(purchase_buttons,text='EDIT / UPDATE SELECTED PURCHASE',command=lambda:v66_purchase_action('edit')).pack(side='left',padx=4)
    ttk.Button(purchase_buttons,text='DELETE SELECTED PURCHASE',command=lambda:v66_purchase_action('delete')).pack(side='left',padx=4)
    ttk.Button(purchase_buttons,text='RESET SELECTION',command=lambda:purchase_manage_tree.selection_remove(purchase_manage_tree.selection())).pack(side='left',padx=4)
    payment_buttons=ttk.Frame(payment_manage_tab);payment_buttons.pack(fill='x',pady=4)
    ttk.Button(payment_buttons,text='EDIT / UPDATE PAYMENT',command=lambda:v66_payment_action('edit')).pack(side='left',padx=4)
    ttk.Button(payment_buttons,text='DELETE SELECTED PAYMENT',command=lambda:v66_payment_action('delete')).pack(side='left',padx=4)
    ttk.Button(payment_buttons,text='RESET SELECTION',command=lambda:payment_manage_tree.selection_remove(payment_manage_tree.selection())).pack(side='left',padx=4)
    ttk.Button(payment_buttons,text='REFRESH HISTORY',command=v66_refresh_management).pack(side='left',padx=4)
# A reset clears only the selected row/form, never financial history.


# V26 dedicated packing-bag stock, purchases, supplier settlement and sales.
bag_tab=tabs['Packing Bags']
def open_bag_stock():
    navigate('Products & Stock')
    tab_canvases['Products & Stock'].yview_moveto(0)
    p_name.set('Packing Bag')
    select_catalog_product()
    p_stock.focus_set()
    p_stock.select_range(0,'end')

bag_header=ttk.Frame(bag_tab)
bag_header.pack(fill='x',padx=12,pady=8)
ttk.Label(bag_header,text='Packing Bags | Stock, Purchase & Accounts',
          font=ui.font(19,'bold'),foreground=GREEN).pack(side='left')
bag_stock_button=Action(bag_header,ui,'Bag stock & price',open_bag_stock,glyph='Products & Stock',
                        kind='line',background=BG,size=14,pad=10)
bag_stock_button.pack(side='left',padx=ui.px(18))
bag_summary=ttk.Label(bag_tab,text='',font=ui.font(15,'bold'))
bag_summary.pack(anchor='w',padx=12)
bag_totals=ttk.Label(bag_tab,text='',font=ui.font(14),foreground=MUTED)
bag_totals.pack(anchor='w',padx=12,pady=4)
bag_form=ttk.LabelFrame(bag_tab,text='Buy Packing Bags / Stock Inward',padding=10)
bag_form.pack(fill='x',padx=10,pady=7)
for col in (1,3):bag_form.columnconfigure(col,weight=1)
bag_supplier=entry(bag_form,'Supplier',0,width=16)
bag_purchase_qty=entry(bag_form,'Bags purchased (Nos)',0,1,width=10)
bag_purchase_cost=entry(bag_form,'Purchase cost (₹)',1,width=16)
bag_cost_mode=ChoiceBox(bag_form,locale,state='readonly',values=['Total purchase amount','Cost per bag'],width=19)
bag_cost_mode.set('Total purchase amount')
ttk.Label(bag_form,text='Cost entered as').grid(row=2,column=0,sticky='w',padx=5,pady=5)
bag_cost_mode.grid(row=2,column=1,sticky='ew',padx=5,pady=5)
bag_purchase_paid=entry(bag_form,'Paid now',1,1,width=10)
def open_bag_purchase():
    # Keep any unsaved multi-product purchase or current bill intact.
    navigate('Packing Bags')
    tab_canvases['Packing Bags'].yview_moveto(0)
    bag_supplier.focus_set()

def save_bag_purchase():
    try:
        name=bag_supplier.get().strip()
        qty=num(bag_purchase_qty.get() or '0')
        cost=num(bag_purchase_cost.get())
        paid=currency(bag_purchase_paid.get() or '0')
        if not name or qty<=0 or qty!=int(qty):raise ValueError('Enter supplier and positive whole-number bag quantity')
        amount=line_amount(qty,cost) if bag_cost_mode.get()=='Cost per bag' else currency(bag_purchase_cost.get())
        unit_cost=round(amount/qty,6)
        if paid>amount:raise ValueError('Paid now cannot exceed purchase total')
        bag=con.execute("SELECT id FROM products WHERE name='Packing Bag'").fetchone()
        if not bag:
            # Self-heal older databases that were created before the bag item existed.
            with con:
                con.execute("INSERT OR IGNORE INTO products(name,unit,stock,cost,rate,hsn,tax,active) VALUES('Packing Bag','Nos',0,0,0,'',0,1)")
            bag=con.execute("SELECT id FROM products WHERE name='Packing Bag'").fetchone()
        with con:
            cur=con.execute('INSERT INTO purchases(created,supplier,product_id,qty,unit_cost,amount,paid) VALUES(?,?,?,?,?,?,?)',
                (datetime.now().isoformat(timespec='seconds'),name,bag[0],qty,unit_cost,amount,paid))
            post_purchase_stock(cur.lastrowid)
        for e in (bag_purchase_qty,bag_purchase_cost,bag_purchase_paid):e.delete(0,'end')
        refresh_all()
        messagebox.showinfo('Saved',f'{int(qty)} packing bags added to stock. Supplier balance updated.')
    except (ValueError,sqlite3.Error) as ex:messagebox.showerror('Bag purchase',str(ex))
ttk.Button(bag_form,text='SAVE BAG PURCHASE + UPDATE STOCK',command=save_bag_purchase).grid(row=3,column=0,columnspan=4,pady=8)

bag_pay=ttk.LabelFrame(bag_tab,text='Pay Bag Supplier',padding=10)
# Supplier payments are managed centrally in Purchases to avoid duplicate controls.
# bag_pay is retained for backward-compatible refresh code, but not displayed.
# bag_pay.pack(fill='x',padx=10,pady=7)
ttk.Label(bag_pay,text='Supplier').grid(row=0,column=0,padx=5)
bag_supplier_choice=ttk.Combobox(bag_pay,state='readonly',width=28);bag_supplier_choice.grid(row=0,column=1,padx=5)
bag_pay_amount=entry(bag_pay,'Payment ₹',0,1)
bag_pay_method=ChoiceBox(bag_pay,locale,state='readonly',values=['Cash','UPI','Bank Transfer','Card'],width=16)
bag_pay_method.set('Cash')
ttk.Label(bag_pay,text='Method').grid(row=1,column=0,padx=5)
bag_pay_method.grid(row=1,column=1,padx=5)
def save_bag_supplier_payment():
    try:
        name=bag_supplier_choice.get().strip()
        amount=currency(bag_pay_amount.get())
        if not name or amount<=0:raise ValueError('Choose supplier and enter positive payment')
        # Shared supplier account: payments are supplier-wide, never counted twice.
        due=con.execute('SELECT COALESCE(SUM(amount-paid),0) FROM purchases WHERE supplier=?',(name,)).fetchone()[0]
        due-=con.execute('SELECT COALESCE(SUM(amount),0) FROM supplier_payments WHERE supplier=?',(name,)).fetchone()[0]
        # Supplier prepayments are valid and appear as negative outstanding (advance).
        with con:
            con.execute('INSERT INTO supplier_payments(supplier,created,amount,method) VALUES(?,?,?,?)',
                (name,datetime.now().isoformat(timespec='seconds'),amount,bag_pay_method.get()))
        bag_pay_amount.delete(0,'end')
        refresh_all()
        messagebox.showinfo('Payment saved','Supplier account outstanding has been reduced.')
    except (ValueError,sqlite3.Error) as ex:messagebox.showerror('Bag supplier payment',str(ex))
ttk.Button(bag_pay,text='RECORD SUPPLIER PAYMENT',command=save_bag_supplier_payment).grid(row=1,column=2,padx=8)

bag_sales_frame=ttk.LabelFrame(bag_tab,text='Packing Bag Sales (Saved Invoices)',padding=8)
bag_sales_frame.pack(fill='x',padx=10,pady=7)
bag_sales_tree=ttk.Treeview(bag_sales_frame,columns=('Date','Invoice','Customer','Bags','Sales Amount'),show='headings',height=7)
for col,width in zip(bag_sales_tree['columns'],(148,174,140,75,169)):
    bag_sales_tree.heading(col,text=col);bag_sales_tree.column(col,width=width)
bag_sales_tree.pack(fill='x')
bag_purchase_frame=ttk.LabelFrame(bag_tab,text='Bag Purchases / Supplier Outstanding',padding=8)
bag_purchase_frame.pack(fill='x',padx=10,pady=7)
bag_purchase_tree=ttk.Treeview(bag_purchase_frame,columns=('Date','Supplier','Bags','Cost / Bag','Total','Paid at Purchase'),show='headings',height=6)
for col,width in zip(bag_purchase_tree['columns'],(148,130,65,117,117,159)):
    bag_purchase_tree.heading(col,text=col);bag_purchase_tree.column(col,width=width)
bag_purchase_tree.pack(fill='x')
bag_supplier_tree=ttk.Treeview(bag_purchase_frame,columns=('Supplier','All Purchases','All Payments','Outstanding'),show='headings',height=5)
for col in ('Supplier','All Purchases','All Payments','Outstanding'):
    bag_supplier_tree.heading(col,text=col);bag_supplier_tree.column(col,width=180)
# Supplier ledger is shown centrally in Purchases; no duplicate table here.
# bag_supplier_tree.pack(fill='x',pady=5)
def refresh_bag_management():
    bag=con.execute("SELECT id,stock,cost FROM products WHERE name='Packing Bag'").fetchone()
    if not bag:return
    bid,stock,cost=bag
    sold=con.execute("SELECT COALESCE(SUM(qty),0),COALESCE(SUM(line_total),0) FROM invoice_items WHERE description='Packing Bag'").fetchone()
    bought=con.execute('SELECT COALESCE(SUM(qty),0),COALESCE(SUM(amount),0) FROM purchases WHERE product_id=?',(bid,)).fetchone()
    locale.update(bag_summary,f'Purchased: {bought[0]:,.0f} Nos    |    Sold (all saved bills): {sold[0]:,.0f} Nos    |    Available: {stock:,.0f} Nos')
    locale.update(bag_totals,f'Sales {money(sold[1])}    |    Purchase cost: {money(bought[1])}')
    fill(bag_sales_tree,[(d[:16].replace('T',' '),inv,cust,qty,money(amt)) for d,inv,cust,qty,amt in rows("""
        SELECT i.created,i.number,COALESCE(c.name,'Walk-in'),SUM(ii.qty),SUM(ii.line_total)
        FROM invoice_items ii JOIN invoices i ON i.id=ii.invoice_id
        LEFT JOIN customers c ON c.id=i.customer_id
        WHERE ii.description='Packing Bag' GROUP BY i.id ORDER BY i.created DESC LIMIT 500""")])
    bag_purchase_tree.delete(*bag_purchase_tree.get_children())
    for pid,d,n,q,c,t,pay in rows("""SELECT id,created,supplier,qty,unit_cost,amount,paid
        FROM purchases WHERE product_id=? ORDER BY id DESC LIMIT 500""",(bid,)):
        bag_purchase_tree.insert('', 'end', iid=str(pid), values=(d[:16].replace('T',' '),n,q,money(c),money(t),money(pay)))
    bag_payment_history_tree.delete(*bag_payment_history_tree.get_children())
    for payid,supplier,created,amount,method in rows('SELECT id,supplier,created,amount,method FROM supplier_payments ORDER BY id DESC LIMIT 500'):
        bag_payment_history_tree.insert('', 'end', iid=str(payid), values=(created[:16].replace('T',' '),supplier,money(amount),method))
    names=[x[0] for x in rows('SELECT supplier FROM purchases WHERE product_id=? UNION SELECT supplier FROM supplier_payments ORDER BY supplier COLLATE NOCASE',(bid,))]
    bag_supplier_choice['values']=names
    bag_supplier_tree.delete(*bag_supplier_tree.get_children())
    for name in names:
        total=con.execute('SELECT COALESCE(SUM(amount),0) FROM purchases WHERE supplier=?',(name,)).fetchone()[0]
        paid=con.execute('SELECT COALESCE(SUM(paid),0) FROM purchases WHERE supplier=?',(name,)).fetchone()[0]
        paid+=con.execute('SELECT COALESCE(SUM(amount),0) FROM supplier_payments WHERE supplier=?',(name,)).fetchone()[0]
        bag_supplier_tree.insert('','end',values=(name,money(total),money(paid),money(total-paid)))
# Purchase history: archive + reversible restore, with stock correction.
# Sales history cannot be deleted here because it belongs to customer invoices.
bag_history_buttons=ttk.Frame(bag_tab)
bag_history_buttons.pack(fill='x',padx=12,pady=5)

def delete_selected_bag_purchase():
    import json
    selected=bag_purchase_tree.selection()
    if not selected:
        messagebox.showinfo('Select purchase','Select a row in Bag Purchases first.');return
    try:
        pid=int(selected[0])
        record=con.execute('SELECT id,created,supplier,product_id,qty,unit_cost,amount,paid,group_id FROM purchases WHERE id=?',(pid,)).fetchone()
        if not record:raise ValueError('Purchase not found. Refresh the list.')
        if record[8] is not None:
            raise ValueError('Grouped purchases can only be changed in Purchase history.')
        if v66_supplier_due(record[2],excluding_purchase=pid)<-.001:
            raise ValueError('Cannot delete: supplier payments exceed remaining purchases. Edit/delete payments first.')
        bid=record[3]; qty=record[4]
        stock=con.execute('SELECT stock FROM products WHERE id=?',(bid,)).fetchone()[0]
        if stock+0.00001<qty:raise ValueError('Cannot delete: some of these bags have already been sold. Restore enough stock or correct the sale first.')
        if not messagebox.askyesno('Delete bag purchase',f'Delete {qty:g} bags from {record[2]}?\nStock will decrease by {qty:g}.\nA restorable archive will be kept.'):
            return
        v66_backup()  # Consistent snapshot before any stock/purchase deletion.
        with con:
            check_purchase_snapshot(record)
            con.execute('INSERT INTO bag_history_archive(kind,source_id,deleted_at,payload) VALUES(?,?,?,?)',('purchase',pid,datetime.now().isoformat(timespec='seconds'),json.dumps(record)))
            con.execute('DELETE FROM purchases WHERE id=?',(pid,))
            revise_purchase_stock(record)
        refresh_all()
        messagebox.showinfo('Archived','Purchase deleted and archived. Use Restore Last Deleted Bag Entry to undo.')
    except (ValueError,sqlite3.Error,OSError) as ex:messagebox.showerror('Delete purchase',str(ex))

def restore_last_bag_entry():
    import json
    archive=con.execute('SELECT id,kind,source_id,payload FROM bag_history_archive WHERE restored=0 ORDER BY id DESC LIMIT 1').fetchone()
    if not archive:
        messagebox.showinfo('Restore','No deleted bag entry to restore.');return
    aid,kind,source_id,payload=archive
    data=json.loads(payload)
    if not messagebox.askyesno('Restore bag history',f'Restore last deleted {kind} entry (ID {source_id})?'):return
    try:
        if kind not in ('purchase','payment'):
            raise ValueError('Unsupported archived entry type; no data changed.')
        table='purchases' if kind=='purchase' else 'supplier_payments'
        id_collision=bool(con.execute(f'SELECT 1 FROM {table} WHERE id=?',(source_id,)).fetchone())
        # SQLite may reuse a deleted INTEGER PRIMARY KEY. Restore with a fresh ID
        # rather than overwriting another real transaction or losing the archive.
        if kind=='purchase' and not con.execute('SELECT 1 FROM products WHERE id=?',(data[3],)).fetchone():
            raise ValueError('Original product no longer exists. Restore stopped; archived record remains safe.')
        v66_backup()
        with con:
            if not con.execute('UPDATE bag_history_archive SET restored=1 WHERE id=? AND restored=0',(aid,)).rowcount:
                raise ValueError('The selected entry was already restored.')
            if kind=='purchase':
                # Older archive entries have 8 fields; V76 archives also retain group_id.
                purchase_data = list(data[:8])
                original_group_id = data[8] if len(data)>8 else None
                if original_group_id is not None and not con.execute('SELECT 1 FROM purchase_groups WHERE id=?',(original_group_id,)).fetchone():
                    original_group_id = None
                if id_collision:
                    restored=con.execute('INSERT INTO purchases(created,supplier,product_id,qty,unit_cost,amount,paid,group_id) VALUES(?,?,?,?,?,?,?,?)',(*purchase_data[1:],original_group_id))
                else:
                    restored=con.execute('INSERT INTO purchases(id,created,supplier,product_id,qty,unit_cost,amount,paid,group_id) VALUES(?,?,?,?,?,?,?,?,?)',(*purchase_data,original_group_id))
                post_stock('purchase',restored.lastrowid,data[3],data[4],data[1])
            else:
                if id_collision:
                    con.execute('INSERT INTO supplier_payments(supplier,created,amount,method,reference) VALUES(?,?,?,?,?)',data[1:])
                else:
                    con.execute('INSERT INTO supplier_payments(id,supplier,created,amount,method,reference) VALUES(?,?,?,?,?,?)',data)
        refresh_all()
        messagebox.showinfo('Restored','Archived entry restored. Stock and supplier balances refreshed.' + (' A new transaction ID was assigned because the original ID was already in use.' if id_collision else ''))
    except (ValueError,sqlite3.Error,OSError) as ex:messagebox.showerror('Restore safely stopped',str(ex))

def delete_selected_bag_supplier_payment():
    import json
    selected=bag_payment_history_tree.selection()
    if not selected:
        messagebox.showinfo('Select payment','Select a row in Supplier Payment History first.');return
    try:
        pid=int(selected[0])
        record=con.execute('SELECT id,supplier,created,amount,method,reference FROM supplier_payments WHERE id=?',(pid,)).fetchone()
        if not record:raise ValueError('Payment not found.')
        if not messagebox.askyesno('Delete supplier payment',f'Delete payment {money(record[3])} to {record[1]}?\nThis will update the supplier balance.'):
            return
        v66_backup()  # Preserve original supplier payment before deletion.
        with con:
            con.execute('INSERT INTO bag_history_archive(kind,source_id,deleted_at,payload) VALUES(?,?,?,?)',('payment',pid,datetime.now().isoformat(timespec='seconds'),json.dumps(record)))
            con.execute('DELETE FROM supplier_payments WHERE id=?',(pid,))
        refresh_all()
    except (ValueError,sqlite3.Error) as ex:messagebox.showerror('Delete payment',str(ex))

ttk.Button(bag_history_buttons,text='DELETE SELECTED BAG PURCHASE',command=delete_selected_bag_purchase).pack(side='left',padx=4)
# Supplier payment deletion is available in Purchases > Supplier Payment History.
ttk.Button(bag_history_buttons,text='RESTORE LAST DELETED BAG ENTRY',command=restore_last_bag_entry).pack(side='left',padx=4)

bag_payment_frame=ttk.LabelFrame(bag_tab,text='Supplier Payment History (Select to Delete)',padding=8)
# Hide duplicate supplier payment history; keep tree for refresh compatibility.
# bag_payment_frame.pack(fill='x',padx=10,pady=5)
bag_payment_history_tree=ttk.Treeview(bag_payment_frame,columns=('Date','Supplier','Amount','Method'),show='headings',height=5)
for col in ('Date','Supplier','Amount','Method'):
    bag_payment_history_tree.heading(col,text=col)
    bag_payment_history_tree.column(col,width=160)
bag_payment_history_tree.pack(fill='x')

def choose_bag_supplier(_=None):
    sel=bag_supplier_tree.selection()
    if sel:bag_supplier_choice.set(bag_supplier_tree.item(sel[0],'values')[0])
bag_supplier_tree.bind('<<TreeviewSelect>>',choose_bag_supplier)
ttk.Button(bag_tab,text='Refresh Bag Stock & Accounts',command=refresh_bag_management).pack(anchor='w',padx=12,pady=7)

# Customer x product sales matrix, based on saved invoice line items.
customer_product_box=ttk.LabelFrame(tabs['Daily & Customer Sales'],text='Product sales by customer',padding=10)
customer_product_box.pack(side='bottom',fill='x',padx=8,pady=6)
cp_filters=ttk.Frame(customer_product_box);cp_filters.pack(fill='x')
field_headers(cp_filters,('Customer','From (YYYY-MM-DD)','To (YYYY-MM-DD)'))
cp_filters.columnconfigure(0,weight=1)
cp_customer=ttk.Combobox(cp_filters,state='readonly',width=20)
cp_from=ttk.Entry(cp_filters,width=12)
cp_to=ttk.Entry(cp_filters,width=12)
for col,widget in enumerate((cp_customer,cp_from,cp_to)):
    widget.grid(row=1,column=col,padx=5,sticky='ew')
cp_tree=table(customer_product_box,('Product','Unit','Quantity','Sales Amount'),(265,100,155,175))
cp_tree.configure(height=6)
for col in ('Quantity','Sales Amount'):
    cp_tree.heading(col,anchor='e')
    cp_tree.column(col,anchor='e')
def refresh_customer_product_report():
    cp_tree.delete(*cp_tree.get_children())
    cid=combo_id(cp_customer.get())
    if not cid:return
    try:
        for value in (cp_from.get().strip(),cp_to.get().strip()):
            if value:datetime.strptime(value,'%Y-%m-%d')
    except ValueError:return messagebox.showerror('Date','Use YYYY-MM-DD')
    data=rows("""SELECT COALESCE(p.name,ii.description),COALESCE(p.unit,'-'),ROUND(SUM(ii.qty),2),ROUND(SUM(ii.line_total),2)
    FROM invoice_items ii JOIN invoices i ON i.id=ii.invoice_id
    LEFT JOIN products p ON p.id=ii.product_id
    WHERE i.customer_id=? AND (?='' OR substr(i.created,1,10)>=?) AND (?='' OR substr(i.created,1,10)<=?)
    GROUP BY COALESCE(p.name,ii.description),COALESCE(p.unit,'-') ORDER BY 1""",
    (cid,cp_from.get().strip(),cp_from.get().strip(),cp_to.get().strip(),cp_to.get().strip()))
    for name,unit,qty,amount in data:cp_tree.insert('', 'end',values=(name,unit,qty,money(amount)))
ttk.Button(cp_filters,text='Show sales',command=refresh_customer_product_report).grid(row=1,column=3,padx=5)

# V43 daily opening / stock-in / stock-out / closing, per product.
stock_day_tab=tabs['Daily Stock Register']
ttk.Label(stock_day_tab,text='DAILY STOCK REGISTER | PRODUCT-WISE IN / OUT / BALANCE',
          font=ui.font(21,'bold'),foreground=GREEN).pack(anchor='w',padx=12,pady=10)
ttk.Label(stock_day_tab,text='Today closing automatically becomes tomorrow opening. Purchases add; saved sales deduct.').pack(anchor='w',padx=12)
stock_day_controls=ttk.Frame(stock_day_tab);stock_day_controls.pack(fill='x',padx=12,pady=10)
ttk.Label(stock_day_controls,text='Date (YYYY-MM-DD)').pack(side='left',padx=4)
stock_day_date=ttk.Entry(stock_day_controls,width=14)
stock_day_date.insert(0,datetime.now().strftime('%Y-%m-%d'))
stock_day_date.pack(side='left',padx=5)
ttk.Label(stock_day_controls,text='Product').pack(side='left',padx=6)
stock_day_product=ttk.Combobox(stock_day_controls,state='readonly',width=29)
stock_day_product.pack(side='left',padx=4)
stock_day_product['values']=['All Products']+[name for name,unit in STOCK_CATALOG]
stock_day_product.set('All Products')
stock_day_table=ttk.Treeview(stock_day_tab,columns=('Product','Unit','Opening','Stock IN','Stock OUT','Closing'),show='headings',height=17)
for _col,_width in [('Product',230),('Unit',90),('Opening',115),('Stock IN',115),('Stock OUT',115),('Closing',115)]:
    stock_day_table.heading(_col,text=_col);stock_day_table.column(_col,width=_width,anchor='w' if _col=='Product' else 'e')
stock_day_table.pack(fill='both',expand=True,padx=12,pady=8)
stock_day_note=ttk.Label(stock_day_tab,text='',foreground=GREEN)
stock_day_note.pack(anchor='w',padx=12,pady=4)

def stock_register_rows(day):
    # Opening and same-day turnover must use the same effective ledger.
    # Posting dates follow original bills, including later restores and edits.
    # A sale entered on the first day of use can refer to an earlier day.
    result=[]
    for pid,name,unit,initial in rows('''SELECT p.id,p.name,p.unit,b.initial_qty
            FROM products p JOIN stock_register_baseline b ON b.product_id=p.id
            WHERE substr(b.started,1,10)<=? OR EXISTS(
                SELECT 1 FROM stock_register_movements m WHERE m.product_id=p.id AND m.day<=?
            ) ORDER BY p.id''',(day,day)):
        if name not in dict(PRODUCT_CATALOG) and name!='Packing Bag':continue
        cutoff_id,cutoff_time=stock_cutoff(pid,day)
        if cutoff_time:initial=0
        prior,stock_in,stock_out=con.execute('''SELECT
            COALESCE(SUM(CASE WHEN day<? THEN qty_in-qty_out END),0),
            COALESCE(SUM(CASE WHEN day=? THEN qty_in END),0),
            COALESCE(SUM(CASE WHEN day=? THEN qty_out END),0)
            FROM stock_register_movements WHERE product_id=? AND id>COALESCE(?,0)
              AND (? IS NOT NULL OR REPLACE(changed,' ','T')>?)''',
            (day,day,day,pid,cutoff_id,cutoff_id,cutoff_time)).fetchone()
        opening=initial+prior
        result.append((name,unit,round(opening,4),round(stock_in,4),
                       round(stock_out,4),round(opening+stock_in-stock_out,4)))
    order={name:i for i,(name,unit) in enumerate(PRODUCT_CATALOG)}
    result.sort(key=lambda r:order.get(r[0],999))
    return result

def valid_stock_date():
    day=stock_day_date.get().strip()
    try:return datetime.strptime(day,'%Y-%m-%d').date().isoformat()==day
    except ValueError:return False

def refresh_daily_stock_register():
    day=stock_day_date.get().strip()
    try:datetime.strptime(day,'%Y-%m-%d')
    except ValueError:
        messagebox.showerror('Invalid date','Enter date in YYYY-MM-DD format.');return
    product=stock_day_product.get()
    data=stock_register_rows(day)
    if product!='All Products':data=[r for r in data if r[0]==product]
    def quantity_text(value):
        return f'{value:.4f}'.rstrip('0').rstrip('.')
    fill(stock_day_table,[(name,unit,*map(quantity_text,amounts)) for name,unit,*amounts in data])
    locale.update(stock_day_note,f'{len(data)} product(s) | Date: {day} | Each product keeps its own unit (Kg / Nos / Litre).')

def export_daily_stock_csv():
    day=stock_day_date.get().strip()
    try:datetime.strptime(day,'%Y-%m-%d')
    except ValueError:return messagebox.showerror('Date','Enter YYYY-MM-DD date first')
    data=stock_register_rows(day)
    product=stock_day_product.get()
    if product!='All Products':data=[r for r in data if r[0]==product]
    path=filedialog.asksaveasfilename(defaultextension='.csv',initialfile=f'ASCT_Daily_Stock_{day}.csv',filetypes=[('CSV','*.csv')])
    if not path:return
    with open(path,'w',newline='',encoding='utf-8-sig') as f:
        writer=csv.writer(f);writer.writerow(['Date','Product','Unit','Opening','Stock IN','Stock OUT','Closing'])
        for row in data:writer.writerow([day,*row])
    messagebox.showinfo('Export','Daily stock CSV saved successfully.')

ttk.Button(stock_day_controls,text='VIEW DAILY STOCK',command=refresh_daily_stock_register).pack(side='left',padx=6)
ttk.Button(stock_day_controls,text='EXPORT CSV',command=export_daily_stock_csv).pack(side='left',padx=6)

# Billing
f=tabs['New Bill']
def caption(parent,text,size=14,color=MUTED,bold=True,**kw):
    return tk.Label(parent,text=text,bg=WHITE,fg=color,font=ui.font(size,'bold' if bold else 'normal'),
                    padx=0,pady=0,bd=0,anchor='w',**kw)

bill_datetime=tk.StringVar()
bill_date=tk.StringVar()
customer_search=tk.StringVar()
available_stock=tk.StringVar()
bill_customer_panel=Panel(f,ui,padx=16,pady=11)
customer_fields=bill_customer_panel.body
customer_fields.columnconfigure(0,weight=4)
customer_fields.columnconfigure(1,weight=3)
caption(customer_fields,'Customer').grid(row=0,column=0,sticky='w',pady=(0,5))
caption(customer_fields,'Find by name or phone').grid(row=0,column=1,sticky='w',padx=14,pady=(0,5))
bill_contact=tk.Frame(customer_fields,bg=WHITE)
bill_contact.grid(row=1,column=0,sticky='ew')
new_contact_button=Action(bill_contact,ui,'',new_customer_from_bill,glyph='plus',kind='soft',size=14,pad=8,height=38)
new_contact_button.pack(side='right',padx=(6,0))
bill_customer=ttk.Combobox(bill_contact,state='readonly',width=10)
bill_customer.pack(side='left',fill='x',expand=True)
bill_search=ttk.Entry(customer_fields,textvariable=customer_search,width=10)
bill_search.grid(row=1,column=1,sticky='ew',padx=14)
account_action=Action(customer_fields,ui,'Account payment',lambda:quick_customer_payment(),kind='soft',
                      glyph='Customer Ledger',size=14)
date_caption=caption(customer_fields,'Bill date')
bill_calendar=BillDatePicker(customer_fields,ui,bill_date)

bill_entry=Panel(f,ui,padx=14,pady=12)
top=bill_entry.body
top.columnconfigure(0,weight=6)
top.columnconfigure(1,weight=1)
top.columnconfigure(2,weight=2)
def bill_field(widget,row,col):
    widget.grid(row=row,column=col,sticky='ew',padx=4,pady=4)
    return widget

bill_field(caption(top,'Product'),0,0)
bill_field(caption(top,'Qty'),0,1)
bill_rate_label=bill_field(caption(top,'Rate / unit'),0,2)
bill_product=bill_field(ttk.Combobox(top,state='readonly',width=12),1,0)
bill_qty=bill_field(ttk.Entry(top,width=6),1,1)
bill_rate=bill_field(ttk.Entry(top,width=8),1,2)
bill_field(Action(top,ui,'Add item',lambda:add_to_cart(),glyph='plus',size=14,pad=10),1,3)
stock_label=bill_field(caption(top,'',14,GREEN,False,textvariable=available_stock),2,0)
bill_field(caption(top,'Bags'),2,1)
bill_field(caption(top,'Rate / bag'),2,2)
bag_status=bill_field(tk.Frame(top,bg=WHITE),3,0)
caption(bag_status,'Packing bags',14,INK).pack(anchor='w')
bag_stock_label=caption(bag_status,'Bags left',13,GREEN,False)
bag_stock_label.pack(anchor='w')
bag_qty=bill_field(ttk.Entry(top,width=6),3,1)
bag_rate=bill_field(ttk.Entry(top,width=8),3,2)
add_bags_button=bill_field(Action(top,ui,'Add bags',lambda:add_bags(),glyph='Packing Bags',
                                  kind='soft',size=14,pad=10),3,3)

bill_items=Panel(f,ui,padx=16,pady=12)
bill_info=tk.Frame(bill_items.body,bg=WHITE)
bill_info.pack(fill='x',pady=(0,8))
item_count=caption(bill_info,'Items  (0)',18,INK)
item_count.pack(side='left')
hold_button=Action(bill_info,ui,'Hold   F6',lambda:hold_current_bill(),kind='soft',size=14,height=34,pad=9)
hold_button.pack(side='left',padx=(12,6))
held_button=Action(bill_info,ui,'Held (0)',lambda:open_held_bills(),kind='line',size=14,height=34,pad=9)
held_button.pack(side='left')
Action(bill_info,ui,'Clear bill',lambda:clear_cart(),kind='danger',size=14,height=34,pad=10).pack(side='right')
Action(bill_info,ui,'Remove item',lambda:remove_cart(),kind='soft',size=14,height=34,pad=10).pack(side='right',padx=7)
cart=[]
_bag_rate_snapshot=None
def reset_bag_entry():
    global _bag_rate_snapshot
    bag_qty.delete(0,'end')
    bag_rate.delete(0,'end')
    _bag_rate_snapshot=None
    if bill_product.get().endswith(' | Packing Bag'):
        selected_product()

def stock_preview():
    global _bag_rate_snapshot
    pid=combo_id(bill_product.get())
    product=con.execute('SELECT stock,unit FROM products WHERE id=?',(pid,)).fetchone()
    if product:
        remaining=product[0]-sum(x['qty'] for x in cart if x['pid']==pid)
        available_stock.set(f'Available  {remaining:,.4f}'.rstrip('0').rstrip('.')+' '+product[1])
    else:
        available_stock.set('Choose a product')
    bag=con.execute("SELECT id,stock,rate FROM products WHERE name='Packing Bag' AND active=1").fetchone()
    left=bag[1]-sum(row['qty'] for row in cart if row['pid']==bag[0]) if bag else 0
    locale.update(bag_stock_label,f'Bags left: {max(0,left):,.0f}',fg=GREEN if left>0 else '#A34B08')
    # Both entry paths use the selling rate. Do not overwrite a manual quote on a stock refresh.
    latest=str(bag[2]) if bag and bag[2]>0 else ''
    if _bag_rate_snapshot!=latest:
        if bag_rate.get()==(_bag_rate_snapshot or ''):
            bag_rate.delete(0,'end')
            bag_rate.insert(0,latest)
        _bag_rate_snapshot=latest
_rate_snapshot=None
def selected_product(_=None):
    global _rate_snapshot
    pid=combo_id(bill_product.get())
    if pid:
        r=con.execute('SELECT rate,unit FROM products WHERE id=?',(pid,)).fetchone()
        _rate_snapshot=(pid,*r)
        locale.update(bill_rate_label,f'Rate / {r[1]}')
        bill_rate.delete(0,'end');bill_rate.insert(0,str(r[0]))
        bill_qty.delete(0,'end');bill_qty.insert(0,'1')
        if _ is not None:
            bill_qty.focus_set()
            bill_qty.select_range(0,'end')
    stock_preview()

bill_product.bind('<<ComboboxSelected>>',selected_product)
bill_qty.bind('<Return>',lambda e:(bill_rate.focus_set(),bill_rate.select_range(0,'end')))
bill_rate.bind('<Return>',lambda e:add_to_cart())
bag_qty.bind('<Return>',lambda e:(bag_rate.focus_set(),bag_rate.select_range(0,'end')))
bag_rate.bind('<Return>',lambda e:add_bags())
cart_wrap=tk.Frame(bill_items.body,bg=WHITE)
cart_wrap.pack(fill='both',expand=True)
cart_cols=('Product','Qty','Rate','GST %','Line total')
cart_tree=ttk.Treeview(cart_wrap,columns=cart_cols,show='headings',selectmode='extended',height=4)
for col in cart_cols:
    align='w' if col=='Product' else 'e'
    cart_tree.column(col,width=40,anchor=align,stretch=False)
    cart_tree.heading(col,text=col,anchor=align)
cart_scroll=ttk.Scrollbar(cart_wrap,orient='vertical',command=cart_tree.yview)
cart_scroll.pack(side='right',fill='y')
cart_horizontal=ttk.Scrollbar(cart_wrap,orient='horizontal',command=cart_tree.xview)
cart_tree.configure(xscrollcommand=cart_horizontal.set)
cart_tree.configure(yscrollcommand=cart_scroll.set)
cart_tree.pack(side='left',fill='both',expand=True)
def fit_cart(event=None):
    width=cart_tree.winfo_width()
    if width<10:return
    # Keep the actual quantity, rate and line total readable on narrow screens.
    sizes=[ui.px(120)]
    items=cart_tree.get_children()
    for col,n in zip(cart_cols[1:],(.12,.18,.13,.22)):
        cells=[ui.font(15).measure(cart_tree.set(item,col))+ui.px(11) for item in items]
        sizes.append(max(int(width*n),ui.font(14,'bold').measure(col)+ui.px(16),*cells))
    if sum(sizes)>width:
        cart_horizontal.pack(side='bottom',fill='x',before=cart_tree)
    else:
        cart_horizontal.pack_forget()
        sizes[0]+=width-sum(sizes)
    for col,size in zip(cart_cols,sizes):
        cart_tree.column(col,width=size)
cart_tree.bind('<Configure>',fit_cart)
cart_footer=tk.Frame(bill_items.body,bg=WHITE)
cart_footer.pack(fill='x',pady=(6,0))
preview_button=Action(cart_footer,ui,'Preview   F4',lambda:preview_current_bill(),kind='soft',size=14,height=34,pad=11)
preview_button.pack(side='right')
cart_hint=caption(cart_footer,'Double-click quantity or rate to edit',14,MUTED,False)
cart_hint.pack(side='left')

billing_side=Panel(f,ui,padx=17,pady=15)
checkout=billing_side.body
summary_bar=tk.Frame(checkout,bg=WHITE)
summary_head=caption(summary_bar,'Bill total',17,INK)
summary_head.pack(side='left')
output_options=Action(summary_bar,ui,'English  ·  A6',locale.choose,kind='soft',pad=7,size=13,height=29)
output_options.pack(side='right')
total_lbl=caption(checkout,'₹0.00',32,BLUE)
payment_box=tk.Frame(checkout,bg=WHITE)
payment_box.columnconfigure(0,weight=1)
payment_box.columnconfigure(1,weight=1)
caption(payment_box,'Method').grid(row=0,column=0,sticky='w',pady=(0,5))
caption(payment_box,'Paid now (₹)').grid(row=0,column=1,sticky='w',padx=(7,0),pady=(0,5))
bill_method=ChoiceBox(payment_box,locale,state='readonly',values=['Cash','UPI','Bank Transfer','Card','Credit'],width=10)
bill_method.set('Cash')
bill_method.grid(row=1,column=0,sticky='ew')
paid_text=tk.StringVar(value='0')
bill_paid=ttk.Entry(payment_box,width=9,textvariable=paid_text)
bill_paid.grid(row=1,column=1,padx=(7,0),sticky='ew')
def cart_total():return round(sum(x['total'] for x in cart),2)
def bill_stamp():
    now=datetime.now()
    return datetime.combine(parse_bill_date(bill_date.get()),now.time()).isoformat(timespec='seconds')

def bill_position(cid,stamp):
    # Today's invoices include the full live account. Earlier dates must
    # exclude subsequent deposits, bills and invoice payments.
    return customer_account_position(cid,stamp if stamp[:10]<datetime.now().date().isoformat() else None)

def settle_bill():
    try:
        _,credit=bill_position(combo_id(bill_customer.get()),bill_stamp())
    except ValueError as ex:
        return messagebox.showerror('Invalid date',str(ex))
    paid_text.set(f'{max(0,cart_total()-credit):.2f}')
    if bill_method.get()=='Credit':bill_method.set('Cash')
pay_action=Action(checkout,ui,'Pay this bill',settle_bill,kind='soft',height=37)
account_preview=tk.StringVar()
balances_box=tk.Frame(checkout,bg=WHITE)
balances_box.columnconfigure(1,weight=1)
balance_rows=[]
for i,heading in enumerate(('Previous due','Previous advance','Due after payment')):
    title=caption(balances_box,heading,15,INK if i==2 else MUTED,i==2)
    title.grid(row=i*2,column=0,sticky='w',pady=6)
    value=caption(balances_box,'₹0.00',16,INK)
    value.grid(row=i*2,column=1,sticky='e',padx=(5,0),pady=6)
    balance_rows.append((title,value))
    if i!=2:tk.Frame(balances_box,bg=EDGE,height=1).grid(row=i*2+1,columnspan=2,sticky='ew')

def set_print_colour(colour):
    opt=billing_options
    try:
        if opt.print_colour!=colour:opt.save(opt.app_language,opt.bill_language,opt.paper,colour)
        refresh_preferences()
        return True
    except OSError as exc:
        messagebox.showerror('Settings',str(exc))
        return False

bottom=tk.Frame(checkout,bg=WHITE)
print_choices=tk.Frame(bottom,bg=WHITE)
print_choices.pack(fill='x',pady=(0,ui.px(8)))
mono_btn=Action(print_choices,ui,'Black & white',lambda:set_print_colour(False),height=33,pad=7,size=14)
colour_btn=Action(print_choices,ui,'Colour',lambda:set_print_colour(True),height=33,pad=7,size=14)
mono_btn.pack(side='left',fill='x',expand=True,padx=(0,ui.px(3)))
colour_btn.pack(side='right',fill='x',expand=True,padx=(ui.px(3),0))
save_actions=tk.Frame(bottom,bg=WHITE)
save_actions.pack(fill='x')
save_pdf_btn=Action(save_actions,ui,'Save + open PDF',lambda:create_invoice(),glyph='save',height=44)
save_print_btn=Action(save_actions,ui,'Save + print',lambda:save_and_print(),kind='line',glyph='print',height=42)
draft_actions=tk.Frame(checkout,bg=WHITE)
Action(draft_actions,ui,'Save draft',lambda:save_bill_draft(),kind='link',pad=6,height=34,size=14).pack(side='left',expand=True)
Action(draft_actions,ui,'Resume draft',lambda:resume_bill_draft(),kind='link',pad=6,height=34,size=14).pack(side='right',expand=True)
last_actions=tk.Frame(f,bg=BG)
last_bill_text=tk.StringVar(value='Last saved bill')
last_label=tk.Label(last_actions,textvariable=last_bill_text,fg=MUTED,bg=BG,font=ui.font(14,'bold'))
last_label.pack(side='left')
locale.watch(last_label,last_bill_text)
locale.watch(stock_label,available_stock)
Action(last_actions,ui,'Print last bill',lambda:print_last_saved_bill(),kind='line',background=BG,
       size=14,glyph='print').pack(side='right')
Action(last_actions,ui,'WhatsApp last bill',lambda:share_last_bill_quick(),kind='line',
       background=BG,size=14).pack(side='right',padx=8)
bill_layout_key=None

def size_checkout(event=None):
    width=checkout.winfo_width()
    if width<20:return
    total_lbl.configure(font=ui.fit(total_lbl.cget('text'),width,32,17))
    for heading,value in balance_rows:
        limit=balances_box.winfo_width()-heading.winfo_reqwidth()-6
        value.configure(font=ui.fit(value.cget('text'),limit,16,13))

def layout_bill(event=None):
    global bill_layout_key
    px=ui.px
    width=tabs['New Bill'].winfo_width()
    wide=width>=px(905)
    short=root.winfo_height()<px(705)
    key=wide,short,ui.scale
    if key==bill_layout_key:return
    bill_layout_key=key
    page=tabs['New Bill']
    page.columnconfigure(0,weight=1)
    page.columnconfigure(1,minsize=px(334) if wide else 0,weight=0)
    margin=px(12)
    gap=px(6)
    def place(w,row,col=0,span=1):
        w.grid(row=row,column=col,columnspan=span,sticky='nsew',padx=(margin,gap) if wide and span==1 else margin,pady=gap)
    place(bill_customer_panel,0,span=2)
    if wide:
        date_caption.grid(row=0,column=2,columnspan=1,sticky='w',pady=(0,5))
        bill_calendar.grid(row=1,column=2,columnspan=1,sticky='w')
        account_action.grid(row=1,column=3,sticky='e',padx=(px(12),0))
    else:
        date_caption.grid(row=2,column=0,columnspan=2,sticky='w',pady=(px(9),px(4)))
        bill_calendar.grid(row=3,column=0,columnspan=2,sticky='w')
        account_action.grid(row=3,column=1,sticky='e',padx=14)
    place(bill_entry,1)
    place(bill_items,2)
    place(last_actions,4,span=2)
    billing_side.grid(row=1 if wide else 3,column=1 if wide else 0,rowspan=2 if wide else 1,
                      sticky='nsew',padx=(gap if wide else margin,margin),pady=gap)
    for w in checkout.grid_slaves():w.grid_forget()
    for i in range(3):
        checkout.columnconfigure(i,weight=0)
    for i in range(7):checkout.rowconfigure(i,weight=0)
    checkout.columnconfigure(0,weight=1)
    save_pdf_btn.pack_forget()
    save_print_btn.pack_forget()
    if short and wide:
        save_pdf_btn.set(text='Save + PDF',size=14,pad=6,h=42)
        save_print_btn.set(size=14,pad=6)
        save_pdf_btn.pack(side='left',fill='x',expand=True,padx=(0,px(4)))
        save_print_btn.pack(side='left',fill='x',expand=True,padx=(px(4),0))
    else:
        save_pdf_btn.set(text='Save + open PDF',size=15,pad=14,h=44)
        save_print_btn.set(size=15,pad=14)
        save_pdf_btn.pack(fill='x')
        save_print_btn.pack(fill='x',pady=(px(8),0))
    if wide:
        checkout.rowconfigure(3,weight=1)
        summary_bar.grid(row=0,sticky='ew')
        total_lbl.grid(row=1,sticky='w',pady=(0,px(10)))
        payment_box.grid(row=2,sticky='ew')
        pay_action.grid(row=3,sticky='ew',pady=px(8))
        balances_box.grid(row=4,sticky='ew',pady=(0,px(8)))
        bottom.grid(row=5,sticky='ew')
        draft_actions.grid(row=6,sticky='ew',pady=(px(6),0))
    else:
        checkout.columnconfigure(1,weight=1)
        summary_bar.grid(row=0,column=0,sticky='ew')
        total_lbl.grid(row=1,column=0,sticky='w')
        payment_box.grid(row=0,column=1,rowspan=2,sticky='ew',padx=(px(12),0))
        pay_action.grid(row=2,column=1,sticky='ew',padx=(px(12),0))
        balances_box.grid(row=2,column=0,rowspan=2,sticky='ew')
        bottom.grid(row=3,column=1,rowspan=2,sticky='ew',padx=(px(12),0),pady=(px(6),0))
        draft_actions.grid(row=4,column=0,sticky='ew')
    cart_tree.configure(height=3 if short else 4)
    checkout.after_idle(size_checkout)
    fit_cart()
tabs['New Bill'].bind('<Configure>',layout_bill,add='+')
root.bind('<Configure>',lambda e:layout_bill() if e.widget is root else None,add='+')
checkout.bind('<Configure>',size_checkout)
balances_box.bind('<Configure>',size_checkout)
ui.listen(layout_bill)

def refresh_account_preview(*_):
    cid=combo_id(bill_customer.get())
    try:
        due,credit=bill_position(cid,bill_stamp())
    except ValueError:
        for _,amount in balance_rows:locale.update(amount,'—')
        locale.update(balance_rows[2][0],'Invalid date')
        account_preview.set('Invalid date')
        return
    current=cart_total()
    balance_rows[0][1].configure(text=money(due))
    balance_rows[1][1].configure(text=money(credit))
    title,value=balance_rows[2]
    try:
        paid=currency(paid_text.get() or '0')
    except ValueError:
        locale.update(title,'Payment')
        locale.update(value,'Check amount',fg='#AC3423')
        account_preview.set('Check the payment amount. Use up to two decimal places.')
        return
    balance=round(due+current-credit-paid,2)
    status=f'Due after payment  {money(balance)}' if balance>=0 else f'Advance after payment  {money(-balance)}'
    if cid:
        account_preview.set(f'Previous due  {money(due)}     •     Previous advance  {money(credit)}     •     {status}')
        locale.update(title,'Due after payment' if balance>=0 else 'Advance balance')
    else:
        account_preview.set('Walk-in customer     •     '+('Full payment required' if balance else 'Paid in full'))
        locale.update(title,'Balance due' if balance>=0 else 'Excess payment')
    locale.update(value,money(abs(balance)),fg='#A34B08' if balance>0 or (balance<0 and not cid) else GREEN)
    size_checkout()

paid_text.trace_add('write',refresh_account_preview)
bill_date.trace_add('write',refresh_account_preview)
bill_customer.bind('<<ComboboxSelected>>',refresh_account_preview)
def fit_bill_actions(event=None):
    # Reserve room for every action when long Tamil captions meet a narrow cart.
    small=bill_info.winfo_width()<ui.px(680)
    hold_button.set(text='Hold' if small else 'Hold   F6')
    locale.update(item_count,f'({len(cart)})' if small else f'Items  ({len(cart)})')
    if active_hold is not None:
        locale.update(cart_hint,f'Editing held bill #{active_hold}',fg=BLUE)
    else:
        hint='Double-click to edit' if small else 'Double-click quantity or rate to edit'
        locale.update(cart_hint,hint,fg=MUTED)

bill_info.bind('<Configure>',fit_bill_actions)

def render_cart():
    fill(cart_tree,[(x['name'],str(x['qty']).removesuffix('.0'),money(x['rate']),
                     str(x['tax']).removesuffix('.0'),money(x['total'])) for x in cart])
    fit_cart()
    fit_bill_actions()
    total_lbl.config(text=money(cart_total()))
    refresh_account_preview()
    stock_preview()
def _add_bill_line(pid,quantity,price):
    product=con.execute('SELECT name,stock,tax,unit FROM products WHERE id=? AND active=1',(pid,)).fetchone()
    if not product:raise ValueError('Choose a product')
    name,stock,tax,unit=product
    remaining=stock-sum(row['qty'] for row in cart if row['pid']==pid)
    is_bag=name=='Packing Bag'
    if is_bag and (unit!='Nos' or tax!=0):
        raise ValueError('Packing Bag uses Nos and zero GST. Its name and unit are fixed.')
    qty=num(quantity or '0')
    if is_bag:
        if remaining<=0 or qty>remaining:
            left=locale.text(f'Insufficient packing bags. Available: {max(0,remaining):g}')
            hint=locale.text('For bag stock, use Purchase & Stock → Buy bags.')
            raise ValueError(f'{left}\n{hint}')
        if qty<=0 or not qty.is_integer():raise ValueError('Bag count must be a positive whole number')
    rate=num(price or '0')
    if is_bag and rate<=0:raise ValueError('Enter price per bag')
    if qty<=0 or rate<=0:raise ValueError('Choose a product and enter a positive quantity and rate.')
    if qty>remaining+1e-8:raise ValueError(f'Insufficient stock. Available: {max(0,remaining):g}')
    total=line_amount(qty,rate,tax)
    if is_bag:
        # Only combine matching rates when the resulting line preserves the paise total.
        for row in cart:
            if row['pid']==pid and row['rate']==rate and row['tax']==tax:
                combined=line_amount(row['qty']+qty,rate,tax)
                if combined==round(row['total']+total,2):
                    row.update(qty=row['qty']+qty,total=combined)
                    break
        else:
            cart.append(dict(pid=pid,name=name,qty=qty,rate=rate,tax=tax,total=total))
    else:
        cart.append(dict(pid=pid,name=name,qty=qty,rate=rate,tax=tax,total=total))
    render_cart()

def add_to_cart():
    try:
        _add_bill_line(combo_id(bill_product.get()),bill_qty.get(),bill_rate.get())
    except ValueError as ex:messagebox.showerror('Billing error',str(ex))
def add_bags():
    try:
        bag=con.execute("SELECT id FROM products WHERE name='Packing Bag'").fetchone()
        if not bag:raise ValueError('Packing Bag stock item is missing')
        _add_bill_line(bag[0],bag_qty.get(),bag_rate.get())
        bag_qty.delete(0,'end')
    except ValueError as ex:messagebox.showerror('Bag charge',str(ex))
def remove_cart():
    global active_draft,active_hold
    # The Treeview is a view: always remove from the in-memory cart as well.
    active=_active_cart_editor.get('finish') if '_active_cart_editor' in globals() else None
    if active and not active(save=False):return
    selected=cart_tree.selection()
    if not selected:
        return messagebox.showinfo('Remove items','Select one or more bill rows first. Ctrl+Click selects multiple rows.')
    indexes=sorted({cart_tree.index(item) for item in selected},reverse=True)
    if len(indexes)>1 and not messagebox.askyesno('Remove selected items',
        f'Remove {len(indexes)} selected items from this unsaved bill?'):
        return
    for index in indexes:
        if 0<=index<len(cart):cart.pop(index)
    if not cart:
        paid_text.set('0')
        active_draft=active_hold=None
    render_cart()

def clear_cart():
    global active_draft,active_hold
    active=_active_cart_editor.get('finish') if '_active_cart_editor' in globals() else None
    if active:active(save=False)
    if not cart:
        bill_calendar.today()
        return messagebox.showinfo('Clear bill','The bill has no items.')
    if not messagebox.askyesno('Clear all bill items',
        f'Remove all {len(cart)} items from the current unsaved bill?\n\n'
        'Existing saved invoices and stock will not be changed.',icon='warning'):
        return
    cart.clear()
    active_draft=active_hold=None
    reset_bag_entry()
    bill_calendar.today()
    paid_text.set('0')
    render_cart()

def delete_selected_cart_key(event):
    # Do not intercept Delete while editing an inline Qty/Rate entry.
    if _active_cart_editor.get('widget') is not None:return
    remove_cart()
    return 'break'

cart_tree.bind('<Delete>',delete_selected_cart_key)

last_saved_invoice_id = None

def confirm_reprint(iid):
    mode=locale.text('Colour' if billing_options.print_colour else 'Black & white')
    summary=f"{receipt_data(iid)['number']}   ·   {billing_options.paper}   ·   {mode}"
    prompt=locale.text('Print this bill on the default Windows printer?')
    hint=locale.text('Use Language & print to change paper or colour.')
    return messagebox.askyesno('Print bill',f'{summary}\n\n{prompt}\n{hint}')

def print_last_saved_bill():
    if last_saved_invoice_id is None:
        messagebox.showinfo("Print bill", "Save a bill first, then click PRINT BILL.")
        return
    try:
        path = existing_or_rebuilt_pdf(last_saved_invoice_id)
        if confirm_reprint(last_saved_invoice_id):
            print_pdf(path, last_saved_invoice_id)
    except Exception as ex:
        messagebox.showerror("Print error", str(ex))

def validate_cart(items):
    if not isinstance(items,list) or not items:
        raise ValueError('Add at least one item.')
    quantities={}
    for item in items:
        if not isinstance(item,dict) or any(type(item[k]) not in (float,int) for k in ('qty','rate','tax','total')):
            raise ValueError('Invalid draft item values.')
        pid=item['pid']
        qty,rate,tax=num(item['qty']),num(item['rate']),num(item['tax'])
        product=con.execute('SELECT name,stock,active,tax,unit FROM products WHERE id=?',(pid,)).fetchone()
        if not product or not product[2] or product[0]!=item['name']:
            raise ValueError('A product has changed or is inactive. Remove it and reselect it.')
        if product[0]=='Packing Bag' and (product[4]!='Nos' or product[3]!=0):
            raise ValueError('Packing Bag uses Nos and zero GST. Its name and unit are fixed.')
        if qty<=0 or rate<=0 or (product[0]=='Packing Bag' and not qty.is_integer()):
            raise ValueError('Use positive quantities and rates, and whole bags.')
        if tax!=product[3] or line_amount(qty,rate,tax)!=item['total'] or item['total']<=0:
            raise ValueError('Check the tax, rate and total for '+product[0]+'. Remove the item and add it again.')
        quantities[pid]=quantities.get(pid,0)+qty
        if quantities[pid]>product[1]+1e-8:
            raise ValueError(f'Insufficient stock for {product[0]}. Available {product[1]:g}.')

def create_invoice(open_output=True):
    global last_saved_invoice_id
    try:
        active=_active_cart_editor.get('finish')
        if active and not active():return
        if not bill_customer.get():raise ValueError('Select a customer or Walk-in.')
        bill_calendar.rollover()
        created=bill_stamp()
        cid=combo_id(bill_customer.get())
        paid=currency(paid_text.get() or '0')
        method=bill_method.get()
        if paid and method=='Credit':
            raise ValueError('Select the payment method for the amount received, or enter zero for credit.')
        with con:
            # Reserve the writer before checking available stock and account balances.
            con.execute('BEGIN IMMEDIATE')
            validate_cart(cart)
            today=datetime.now().date().isoformat()
            if created[:10]<today:
                for product_id in {item['pid'] for item in cart}:
                    _,cutoff=stock_cutoff(product_id,today)
                    if created[:10]<cutoff[:10]:
                        raise ValueError('Bill date precedes the latest stock reset. Choose a date on or after the reset.')
            if cid and not con.execute('SELECT 1 FROM customers WHERE id=?',(cid,)).fetchone():
                raise ValueError('Reselect the customer before billing.')
            total=cart_total()
            opening_due,opening_advance=bill_position(cid,created)
            if not cid and paid!=total:
                raise ValueError('Walk-in bills require exact payment. Select a customer for credit or an advance.')
            invoice_paid=min(paid,total)
            advance=round(max(0,paid-total),2)
            if not setting('gstin').strip() and any(x['tax']>0 for x in cart):
                raise ValueError('GSTIN is blank. Check shop settings and product GST rates before billing.')
            subtotal=round(sum(line_amount(x['qty'],x['rate']) for x in cart),2)
            tax_total=round(total-subtotal,2)
            seq=con.execute('SELECT last_number+1 FROM invoice_sequence WHERE id=1').fetchone()[0]
            con.execute('UPDATE invoice_sequence SET last_number=? WHERE id=1',(seq,))
            invnum=f"ASCT/{created[:10].replace('-','')}/{seq:05d}"
            iid=con.execute('''SELECT MAX(?,1+COALESCE((SELECT MAX(id) FROM invoices),0),
                1+COALESCE((SELECT MAX(invoice_id) FROM deleted_invoices),0))''',(seq,)).fetchone()[0]
            con.execute('''INSERT INTO invoices(id,number,customer_id,created,subtotal,tax_total,total,
                paid,notes,opening_due,opening_advance) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                (iid,invnum,cid,created,subtotal,tax_total,total,invoice_paid,method,opening_due,opening_advance))
            for x in cart:
                item=con.execute('''INSERT INTO invoice_items(invoice_id,product_id,description,qty,rate,
                    tax_rate,line_total) VALUES(?,?,?,?,?,?,?)''',
                    (iid,x['pid'],x['name'],x['qty'],x['rate'],x['tax'],x['total']))
                # Capture unit cost in the sale transaction before a subsequent purchase can change it.
                con.execute('INSERT INTO sale_costs SELECT ?,cost FROM products WHERE id=?',(item.lastrowid,x['pid']))
                post_sale_stock(item.lastrowid,x['pid'],x['qty'],created)
            if invoice_paid>0:
                con.execute('INSERT INTO payments(invoice_id,created,amount,method) VALUES(?,?,?,?)',
                            (iid,created,invoice_paid,method))
            if advance>0:
                con.execute('INSERT INTO customer_payments(customer_id,created,amount,method,reference) VALUES(?,?,?,?,?)',
                            (cid,created,advance,method,'Advance received with '+invnum))
            # A failed sale must leave the hold retrievable and all balances unchanged.
            if active_hold is not None:
                if con.execute('DELETE FROM held_bills WHERE id=?',(active_hold,)).rowcount!=1:
                    raise ValueError(_missing_hold)
    except (ValueError,sqlite3.Error,KeyError,TypeError,OverflowError) as ex:
        messagebox.showerror('Invoice error',str(ex))
        return None
    # From here the sale is committed. Never ask the cashier to retry the sale.
    try:
        last_saved_invoice_id=iid
        _new_cart()
        last_bill_text.set('Saved   '+invnum)
        bill_datetime.set(datetime.now().strftime('%d %b %Y   %I:%M %p'))
        refresh_all()
        try:
            pdf=save_invoice_pdf(iid)
            if not open_output:return iid
            try:
                open_pdf(pdf)
            except Exception as open_ex:
                messagebox.showwarning('Bill saved - PDF not opened',f'Invoice {invnum} was saved and PDF generated at:\n{pdf}\n\nCould not automatically open PDF: {open_ex}')
            if messagebox.askyesno('WhatsApp invoice','Prepare a colour bill image for WhatsApp?\n\nYou will attach and send the PNG yourself.'):
                share_invoice_whatsapp(iid)
        except Exception as ex:
            messagebox.showwarning('Bill saved; PDF issue',f'Invoice {invnum} was saved in database. PDF failed: {ex}')
        return iid
    except Exception as ex:
        messagebox.showwarning('Bill saved',f'{invnum} is saved. Do not re-enter this bill.\nRefresh failed: {ex}')
    return iid
# History and payment
from asct_find import BillFinder
f=tabs['Payments & History']
payment_panel=Panel(f,ui,padx=11,pady=11)
payment_panel.pack(fill='x',padx=8,pady=7)
bar=payment_panel.body
for col,payment_caption in enumerate(('Unpaid invoice','Amount (₹)','Method')):
    tk.Label(bar,text=payment_caption,bg=WHITE,fg=MUTED,font=ui.font(14,'bold')).grid(
        row=0,column=col,sticky='w',padx=5,pady=(0,4))
bar.columnconfigure(0,weight=1)
payment_invoice=ttk.Combobox(bar,state='readonly',width=28)
payment_amount=ttk.Entry(bar,width=11)
payment_method=ChoiceBox(bar,locale,state='readonly',values=['Cash','UPI','Bank Transfer','Card'],width=13)
payment_method.set('UPI')
for col,widget in enumerate((payment_invoice,payment_amount,payment_method)):
    widget.grid(row=1,column=col,padx=5,sticky='ew')
# Search and invoice recovery controls are positioned above the table so they remain visible.
history_finder=BillFinder(f,ui,lambda:filter_history())
history_finder.pack(fill='x',padx=8,pady=3)
history_search,history_search_entry=history_finder.term,history_finder.entry
history_day=history_finder.day
set_history_period=history_finder.set_period
set_history_status=history_finder.set_status
clear_history_filters=history_finder.clear
ttk.Label(f,text='See Customer Ledger for balances after account credits.',
          foreground=MUTED,wraplength=ui.px(720)).pack(anchor='w',padx=13,pady=4)
history_tools=ttk.Frame(f)
history_tools.pack(fill='x',padx=9,pady=4)
history_tree=table(f,('ID','Invoice','Date','Customer','Total','Received','Bill balance','Method'),
                   (48,171,135,121,93,93,98,78))
history_tree.configure(selectmode='extended',height=9,
                       displaycolumns=('Invoice','Date','Customer','Total','Received','Bill balance','Method'))
history_empty=tk.Label(history_tree,text='No matching bills',bg=WHITE,fg=MUTED,font=ui.font(16,'bold'))
for col in ('Total','Received','Bill balance'):
    history_tree.heading(col,anchor='e')
    history_tree.column(col,anchor='e')
for col in ('Invoice','Date','Customer'):
    history_tree.heading(col,anchor='w')
history_tree.column('Method',anchor='center')
ttk.Label(f,text='Double-click a bill to view it. Use Ctrl or Shift to select multiple bills for the 30-day recycle bin.',
          foreground=MUTED,font=ui.font(13),wraplength=ui.px(730)).pack(anchor='w',padx=13)
def collectible_invoices():
    # An account payment may already cover part or all of an invoice. Leave
    # historic rows untouched and apply those credits to the oldest bills first.
    remaining={}
    for iid,number,cid,name,balance in rows("""SELECT i.id,i.number,i.customer_id,
            COALESCE(c.name,'Walk-in'),ROUND(i.total-i.paid,2) FROM invoices i
            LEFT JOIN customers c ON c.id=i.customer_id WHERE i.total-i.paid>0.005
            ORDER BY i.created DESC,i.id DESC"""):
        if cid is not None:
            if cid not in remaining:remaining[cid]=customer_account_position(cid)[0]
            balance=min(remaining[cid],balance)
            remaining[cid]=round(remaining[cid]-balance,2)
        if balance>0:yield iid,number,name,balance

def filter_history():
    data=history_finder.results(con,money)
    fill(history_tree,((a,b,d,c,money(t),money(p),money(bal),n)
                       for a,b,d,c,t,p,bal,n in data))
    history_tree.yview_moveto(0)
    if data:history_empty.place_forget()
    else:history_empty.place(relx=.5,y=ui.px(90),anchor='center')

def refresh_history():
    filter_history()
    old=payment_invoice.get()
    options=[f'{a} | {b} | {c} | Due {bal:.2f}' for a,b,c,bal in collectible_invoices()]
    payment_invoice['values']=options
    payment_invoice.set(old if old in options else '')
def receive_payment():
    try:
        iid=combo_id(payment_invoice.get());amount=currency(payment_amount.get())
        if not iid or amount<=0:raise ValueError('Select invoice and positive amount')
        with con:
            con.execute('BEGIN IMMEDIATE')
            due=next((balance for key,_,_,balance in collectible_invoices() if key==iid),0)
            if amount>due:raise ValueError(f'Only {money(due)} remains after account payments. Use the ledger for advances.')
            updated=con.execute('UPDATE invoices SET paid=ROUND(paid+?,2) WHERE id=? AND total-paid>=?',(amount,iid,amount-0.001)).rowcount
            if not updated:raise ValueError('Amount exceeds pending balance')
            con.execute('INSERT INTO payments(invoice_id,created,amount,method) VALUES(?,?,?,?)',(iid,datetime.now().isoformat(timespec='seconds'),amount,payment_method.get()))
        payment_amount.delete(0,'end');refresh_all();messagebox.showinfo('Payment saved','Customer balance updated')
    except (ValueError,sqlite3.Error) as ex:messagebox.showerror('Payment error',str(ex))
Action(bar,ui,'Receive payment',receive_payment).grid(row=1,column=3,padx=5)

def find_history_bill(event=None):
    navigate('Payments & History')
    def focus_search():
        canvas=tab_canvases['Payments & History']
        canvas.yview_moveto(0)
        canvas.xview_moveto(0)
        history_search_entry.focus_set()
        history_search_entry.selection_range(0,'end')
    root.after_idle(focus_search)
    return 'break'

if 'Payments & History' in nav.buttons:
    root.bind('<Control-f>',find_history_bill,add='+')
    root.bind('<Control-F>',find_history_bill,add='+')

def selected_history_id():
    sel=history_tree.selection()
    if not sel:
        messagebox.showinfo('Select old bill','Please select an invoice in Payments & History first.')
        return None
    return int(history_tree.item(sel[0])['values'][0])

def view_old_bill(event=None):
    iid=selected_history_id()
    if iid is None:return
    inv=con.execute('SELECT i.number,i.created,COALESCE(c.name,"Walk-in Customer"),COALESCE(c.phone,""),i.subtotal,i.tax_total,i.total,i.paid FROM invoices i LEFT JOIN customers c ON c.id=i.customer_id WHERE i.id=?',(iid,)).fetchone()
    if not inv:return messagebox.showerror('Missing record','Invoice record not found in database.')
    number,created,customer,phone,subtotal,tax,total,paid=inv
    win=tk.Toplevel(root)
    win.title(locale.text('Invoice')+'  '+number)
    width=min(ui.px(910),win.winfo_screenwidth()-32)
    height=min(ui.px(630),win.winfo_screenheight()-95)
    win.geometry(f'{width}x{height}')
    win.minsize(min(width,ui.px(690)),min(height,ui.px(410)))
    header=ttk.Frame(win,padding=14);header.pack(fill='x')
    ttk.Label(header,text=locale.text('Invoice')+'  '+number,font=ui.font(22,'bold'),foreground=INK).pack(anchor='w')
    details=ttk.Label(header,text=f'{created.replace("T"," ")}     {customer}     {phone}',wraplength=width-40)
    details.pack(anchor='w',pady=(6,0))
    controls=ttk.Frame(win,padding=10)
    controls.pack(side='bottom',fill='x')
    amounts=ttk.Label(win,text=f'Subtotal {money(subtotal)}     Tax {money(tax)}     Total {money(total)}     Received {money(paid)}     Due {money(total-paid)}',
                      font=ui.font(16,'bold'),wraplength=width-40)
    amounts.pack(side='bottom',anchor='w',padx=14,pady=8)
    def resize_labels(event):
        if event.widget is win:
            for label in (details,amounts):
                label.configure(wraplength=max(1,event.width-40))
    win.bind('<Configure>',resize_labels,add='+')
    area=ttk.Frame(win,padding=10);area.pack(fill='both',expand=True)
    columns=('Description','Qty','Rate','GST %','Amount')
    tr=ttk.Treeview(area,columns=columns,show='headings',height=9)
    for col,w in zip(columns,(240,115,100,72,123)):
        anchor='w' if col=='Description' else 'e'
        tr.heading(col,text=col,anchor=anchor)
        tr.column(col,width=ui.px(w),anchor=anchor)
    scroll=ttk.Scrollbar(area,orient='vertical',command=tr.yview)
    tr.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right',fill='y')
    tr.pack(side='left',fill='both',expand=True)
    for desc,qty,rate,gst,amount,unit in rows('''
        SELECT ii.description,ii.qty,ii.rate,ii.tax_rate,ii.line_total,
               COALESCE(p.unit, CASE WHEN ii.description='Packing Bag' THEN 'Nos' ELSE '' END)
        FROM invoice_items ii LEFT JOIN products p ON p.id=ii.product_id
        WHERE ii.invoice_id=? ORDER BY ii.id''',(iid,)):
        display_qty=f'{qty:g} {unit}'.strip()
        tr.insert('','end',values=(desc,display_qty,f'{rate:,.2f}',f'{gst:g}',f'{amount:,.2f}'))
    ttk.Button(controls,text='Open PDF',command=lambda:open_old_bill_pdf(iid)).pack(side='left',padx=5)
    ttk.Button(controls,text='Recreate PDF',style='Soft.TButton',command=lambda:regenerate_old_bill_pdf(iid)).pack(side='left',padx=5)
    ttk.Button(controls,text='Print preview',style='Soft.TButton',command=lambda:preview_print_pdf(iid)).pack(side='left',padx=4)
    ttk.Button(controls,text='Print again',command=lambda:print_old_bill_pdf(iid)).pack(side='left',padx=5)
    ttk.Button(controls,text='Close',style='Soft.TButton',command=win.destroy).pack(side='right',padx=5)
    locale.walk(win)

def existing_or_rebuilt_pdf(iid):
    path=pdf_location(iid)
    if not path.is_file() or path.stat().st_size==0:
        path=save_invoice_pdf(iid)
    return path

def open_old_bill_pdf(iid=None):
    if iid is None:iid=selected_history_id()
    if iid is None:return
    try:open_pdf(existing_or_rebuilt_pdf(iid))
    except Exception as ex:messagebox.showerror('Open invoice PDF error',str(ex))

def regenerate_old_bill_pdf(iid=None):
    if iid is None:iid=selected_history_id()
    if iid is None:return
    try:
        path=pdf_location(iid)
        if path.is_file() and not messagebox.askyesno('Replace existing PDF',f'{path.name} already exists. Recreate it from saved bill records?'):
            return
        path=save_invoice_pdf(iid, force=True)
        if messagebox.askyesno('PDF recreated',f'Invoice PDF saved at:\n{path}\n\nOpen PDF now?'):
            open_pdf(path)
    except Exception as ex:messagebox.showerror('Recreate invoice PDF error',str(ex))

def print_old_bill_pdf(iid=None):
    if iid is None:iid=selected_history_id()
    if iid is None:return
    try:
        path=existing_or_rebuilt_pdf(iid)
        if confirm_reprint(iid):
            print_pdf(path, iid)
    except Exception as ex:messagebox.showerror('Print old bill error',str(ex))

history_tree.bind('<Double-1>',view_old_bill)
for title,command,kind in (
        ('View bill',view_old_bill,'primary'),
        ('Open PDF',lambda:open_selected_pdf(),'line'),
        ('Recreate PDF',regenerate_old_bill_pdf,'line'),
        ('Print again',print_old_bill_pdf,'line'),
        ('Recycle selected',lambda:delete_history_invoice(),'danger')):
    Action(history_tools,ui,title,command,kind=kind,size=14,pad=10,height=37,
           background=BG).pack(side='right' if kind=='danger' else 'left',padx=3)

def print_selected():
    sel=history_tree.selection()
    if sel:print_invoice(int(history_tree.item(sel[0])['values'][0]))
    else:messagebox.showinfo('Select invoice','Select an invoice from the history table')

# Consistent customer account calculations: invoice receipts plus standalone account receipts.
def customer_balance(cid):
    sale,paid=con.execute('SELECT COALESCE(SUM(total),0),COALESCE(SUM(paid),0) FROM invoices WHERE customer_id=?',(cid,)).fetchone()
    account=con.execute('SELECT COALESCE(SUM(amount),0) FROM customer_payments WHERE customer_id=?',(cid,)).fetchone()[0]
    return round(sale-paid-account+opening_amount(cid),2)

def customer_account_totals():
    return rows('''SELECT c.name,COALESCE(c.phone,''),
       COALESCE((SELECT SUM(total) FROM invoices WHERE customer_id=c.id),0) AS sales,
       COALESCE((SELECT SUM(paid) FROM invoices WHERE customer_id=c.id),0)+
       COALESCE((SELECT SUM(amount) FROM customer_payments WHERE customer_id=c.id),0) AS received,
       COALESCE((SELECT SUM(total-paid) FROM invoices WHERE customer_id=c.id),0)-
       COALESCE((SELECT SUM(amount) FROM customer_payments WHERE customer_id=c.id),0)
       + COALESCE((SELECT amount FROM customer_opening_balances WHERE customer_id=c.id),0) AS balance
       FROM customers c ORDER BY balance DESC, c.name''')

# Private management profitability analysis, using Owner Dashboard totals.
pl_tab=tabs['Profit & Loss']
profit_page=ProfitReport(pl_tab,ui,DB,money,messagebox)
pl_from,pl_to=profit_page.entries
pl_summary,pl_tree=profit_page.summary,profit_page.tree
choose_profit_period=profit_page.choose
refresh_profit_loss=profit_page.refresh

# Reports
f=tabs['Reports & Backup'];summary=ttk.Label(f,text='',font=ui.font(17),justify='left');summary.pack(anchor='w',padx=20,pady=16)
reports_ledger_tree=table(f,('Customer','Phone','Total Sales','Total Paid','Balance'))
def refresh_reports():
    sales=con.execute('SELECT COALESCE(SUM(total),0),COALESCE(SUM(paid),0),COALESCE(SUM(total-paid),0) FROM invoices').fetchone()
    account_received=con.execute('SELECT COALESCE(SUM(amount),0) FROM customer_payments').fetchone()[0]
    expenses=con.execute('SELECT COALESCE(SUM(amount),0) FROM expenses').fetchone()[0]
    data,due,advance=balance_totals()
    locale.update(summary,f'Sales {money(sales[0])}     Received {money(sales[1]+account_received)}     Expenses {money(expenses)}\n'
                        f'Outstanding {money(due)}     Customer advances {money(advance)}')
    fill(reports_ledger_tree,[(n,p,money(s),money(paid),money(due)) for n,p,s,paid,due in data])
actions=ttk.Frame(f,padding=8);actions.pack(fill='x')
def export_csv():
    path=filedialog.asksaveasfilename(defaultextension='.csv',filetypes=[('CSV','*.csv')],initialfile='ASCT_customer_ledger.csv')
    if not path:return
    with open(path,'w',newline='',encoding='utf-8-sig') as out:
        w=csv.writer(out);w.writerow(['Customer','Phone','Total Sales','Total Paid','Balance'])
        w.writerows(customer_account_totals())
    messagebox.showinfo('Export complete',path)
def backup():
    path=filedialog.asksaveasfilename(defaultextension='.db',initialfile='ASCT_backup_'+datetime.now().strftime('%Y%m%d_%H%M')+'.db',filetypes=[('Database','*.db')])
    if path:
        try:
            verified_backup(path)
            messagebox.showinfo('Backup verified',path)
        except (OSError,sqlite3.Error,ValueError,RuntimeError) as ex:
            messagebox.showerror('Backup failed',str(ex))
def add_expense():
    win=tk.Toplevel(root);win.title('Add Expense');win.geometry('400x170');desc=entry(win,'Description',0);amt=entry(win,'Amount ₹',1)
    def save():
        try:
            if not desc.get().strip():raise ValueError('Description required')
            with con:con.execute('INSERT INTO expenses(created,description,amount) VALUES(?,?,?)',(datetime.now().isoformat(timespec='seconds'),desc.get().strip(),num(amt.get())))
            win.destroy();refresh_reports()
        except ValueError as ex:messagebox.showerror('Error',str(ex))
    ttk.Button(win,text='Save Expense',command=save).grid(row=2,column=1,pady=12)
    locale.walk(win)
for name,func in [('Export Customer Ledger CSV',export_csv),('Backup Database',backup),('Add Expense',add_expense)]:ttk.Button(actions,text=name,command=func).pack(side='left',padx=8)

# Editable shop identity; saved locally in the billing database.
f=tabs['Shop Settings']
prefs_bar=ttk.Frame(f)
prefs_bar.pack(fill='x',padx=15,pady=(14,0))
ttk.Button(prefs_bar,text='Language & print',command=locale.choose).pack(side='left')
language_summary=ttk.Label(prefs_bar)
language_summary.pack(side='left',padx=12)
def refresh_preferences():
    app='தமிழ்' if billing_options.app_language=='ta' else 'English'
    bill='தமிழ்' if billing_options.bill_language=='ta' else 'English'
    colour=billing_options.print_colour
    mono_btn.set(kind='line' if colour else 'primary')
    colour_btn.set(kind='primary' if colour else 'line')
    mode=locale.text('Colour' if colour else 'Black & white')
    locale.update(language_summary,locale.text('App language')+'  '+app+'     |     '+
                  locale.text('Bill language')+'  '+bill+'     |     '+billing_options.paper+'   ·   '+mode)
    output_options.set(text=bill+'  ·  '+billing_options.paper)
ui.listen(refresh_preferences)
ttk.Label(f,text='Shop details shown at the top of every printed bill',font=ui.font(17,'bold')).pack(anchor='w',padx=15,pady=12)
settings_frame=ttk.Frame(f,padding=12);settings_frame.pack(fill='x')
settings_inputs={}
for idx,(key,label) in enumerate([('shop_name','Shop name'),('phone','Phone numbers'),('address','Full shop address / PIN'),('email','Business email'),('website','Website'),('gstin','Business GSTIN (optional)'),('logo_path','Logo PNG file')]):
    e=entry(settings_frame,label,idx,width=65);e.insert(0,setting(key));settings_inputs[key]=e

def choose_logo():
    path=filedialog.askopenfilename(title='Choose shop logo',filetypes=[('PNG image','*.png')])
    if path:settings_inputs['logo_path'].delete(0,'end');settings_inputs['logo_path'].insert(0,path)
def save_settings():
    with con:
        for k,e in settings_inputs.items():con.execute('INSERT OR REPLACE INTO business_settings(key,value) VALUES(?,?)',(k,e.get().strip()))
    messagebox.showinfo('Saved','Shop details saved. New invoice prints will use these details.')
ttk.Button(settings_frame,text='Browse Logo',command=choose_logo).grid(row=6,column=2,padx=8)
ttk.Button(f,text='Save Shop Settings',command=save_settings).pack(anchor='w',padx=15,pady=12)
ttk.Label(f,text='GSTIN can be left blank. PDF automatically saves under AppData\\Local\\AS_Coconut_Traders_V72_Fresh_Start\\Customer_Bills\\CustomerName_ID.\nUse Payments & History to open or print invoices. Existing saved bills are not modified.',justify='left').pack(anchor='w',padx=15)

def safe_folder(name):
    # Customer name is display-only; prevent path traversal and invalid Windows characters.
    cleaned=re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_',name).strip(' .')
    return (cleaned[:65] or 'Walk-in Customer')

def pdf_location(iid):
    inv=con.execute('SELECT i.number,COALESCE(c.name,"Walk-in Customer"),COALESCE(c.id,0) FROM invoices i LEFT JOIN customers c ON c.id=i.customer_id WHERE i.id=?',(iid,)).fetchone()
    if not inv:raise ValueError('Invoice not found')
    number,name,cid=inv
    folder=DATA/'Customer_Bills'/f'{safe_folder(name)}_{cid}'
    folder.mkdir(parents=True,exist_ok=True)
    return folder/(safe_folder(number)+billing_options.suffix+'.pdf')

def invoice_items_with_units(iid):
    """Resolve the product unit for each saved invoice line, including old bills.

    A missing/deleted product retains a readable fallback rather than breaking
    reprints. This function does not modify invoice or stock data.
    """
    result=[]
    for desc,qty,rate,tax,amount,unit in rows("""SELECT ii.description,ii.qty,ii.rate,ii.tax_rate,ii.line_total,p.unit
        FROM invoice_items ii LEFT JOIN products p ON p.id=ii.product_id
        WHERE ii.invoice_id=? ORDER BY ii.id""",(iid,)):
        if not unit:
            name=str(desc).strip().lower()
            unit='Nos' if 'bag' in name else 'Kg' if 'coconut' in name or 'copra' in name else 'Nos'
        result.append((desc,qty,rate,tax,amount,str(unit).strip()))
    return result

def receipt_data(iid):
    """Combine the original opening balance and only payments linked to this bill."""
    inv=con.execute("""SELECT i.number,i.created,COALESCE(c.name,'Walk-in Customer'),
        COALESCE(c.phone,''),COALESCE(c.address,''),COALESCE(c.gstin,''),
        i.subtotal,i.tax_total,i.total,i.paid,i.opening_due,i.opening_advance,i.customer_id
        FROM invoices i LEFT JOIN customers c ON c.id=i.customer_id WHERE i.id=?""",(iid,)).fetchone()
    if not inv:raise ValueError('Invoice not found')
    number,created,name,phone,address,gstin,sub,tax,total,paid,due,advance,customer_id=inv
    items=invoice_items_with_units(iid)
    extra=con.execute("""SELECT COALESCE(SUM(cp.amount),0) FROM customer_payments cp
        JOIN invoices i ON i.customer_id=cp.customer_id WHERE i.id=? AND cp.reference=?""",
        (iid,'Advance received with '+number)).fetchone()[0]
    # A credit sale may have no payment at all until a later date. The first
    # payment row alone does not establish that the customer paid at checkout.
    initial,methods=con.execute("""SELECT COALESCE(SUM(amount),0),GROUP_CONCAT(DISTINCT method)
        FROM payments WHERE invoice_id=? AND created=?""",(iid,created)).fetchone()
    amounts=_receipt_amounts(items,sub,tax,total,due,advance,paid,methods,
                             initial=min(initial,paid),extra=extra)
    return dict(number=number,created=created,name=name,phone=phone,address=address,
                gstin=gstin,walkin=customer_id is None,items=items,amounts=amounts,subtotal=sub,tax=tax,total=total)

def _receipt_amounts(items,sub,tax,total,due,advance,paid,methods,*,initial,extra):
    """Use the same totals and signed payment lines on drafts and posted bills."""
    net=round(due+total-advance-paid-extra,2)
    amounts=[]
    if any(item[3] for item in items):
        amounts.extend([('Subtotal',sub),('GST',tax)])
    amounts.append(('Bill total',total))
    if due>0.005:amounts.append(('Previous pending',due))
    if advance>0.005:amounts.append(('Previous advance',-advance))
    if initial+extra>0.005:
        label='Paid now'+(' ('+methods.replace(',',', ')+')' if methods else '')
        amounts.append((label,-round(initial+extra,2)))
    if paid-initial>0.005:amounts.append(('Later receipts',-round(paid-initial,2)))
    amounts.append(('Available advance' if net<0 else 'Pending to pay',abs(net)))
    return amounts

def preview_current_bill():
    """Read checkout values without reserving an invoice number or creating a PDF."""
    from io import BytesIO
    from asct_preview import BillPreview
    try:
        editor=_active_cart_editor.get('finish')
        if editor and not editor():return
        if not bill_customer.get():raise ValueError('Select a customer or Walk-in.')
        bill_calendar.rollover()
        created=bill_stamp()
        cid=combo_id(bill_customer.get())
        paid=currency(paid_text.get() or '0')
        method=bill_method.get()
        if paid and method=='Credit':
            raise ValueError('Select the payment method for the amount received, or enter zero for credit.')
        validate_cart(cart)
        total=cart_total()
        # Let a cashier check a walk-in order before collecting the balance.
        if not cid and paid>total:
            raise ValueError('Walk-in bills require exact payment. Select a customer for credit or an advance.')
        customer=('Walk-in Customer','','','')
        if cid:
            customer=con.execute("""SELECT name,COALESCE(phone,''),COALESCE(address,''),COALESCE(gstin,'')
                FROM customers WHERE id=?""",(cid,)).fetchone()
            if not customer:raise ValueError('Reselect the customer before billing.')
        shop={key:setting(key).strip() for key in ('shop_name','phone','address','website','gstin')}
        if not shop['gstin'] and any(x['tax']>0 for x in cart):
            raise ValueError('GSTIN is blank. Check shop settings and product GST rates before billing.')
        units={}
        today=datetime.now().date().isoformat()
        for item in cart:
            pid=item['pid']
            if pid in units:continue
            if created[:10]<today and created[:10]<stock_cutoff(pid,today)[1][:10]:
                raise ValueError('Bill date precedes the latest stock reset. Choose a date on or after the reset.')
            unit=con.execute('SELECT unit FROM products WHERE id=?',(pid,)).fetchone()
            if not unit:raise ValueError('A product has changed or is inactive. Remove it and reselect it.')
            name=item['name'].strip().lower()
            fallback='Nos' if 'bag' in name else 'Kg' if 'coconut' in name or 'copra' in name else 'Nos'
            units[pid]=str(unit[0] or fallback).strip()
        items=[(x['name'],x['qty'],x['rate'],x['tax'],x['total'],units[x['pid']]) for x in cart]
        sub=round(sum(line_amount(x['qty'],x['rate']) for x in cart),2)
        tax=round(total-sub,2)
        due,advance=bill_position(cid,created)
        initial=min(paid,total)
        amounts=_receipt_amounts(items,sub,tax,total,due,advance,initial,method,
                                 initial=initial,extra=round(paid-initial,2))
        language=billing_options.bill_language
        number=translate('Draft') if language=='ta' else 'Draft'
        data=dict(number=number,created=created,name=customer[0],phone=customer[1],address=customer[2],
                  gstin=customer[3],walkin=not cid,items=items,amounts=amounts,subtotal=sub,tax=tax,total=total)
        paper=billing_options.paper
        logo=receipt_logo().read_bytes()
        def render(monochrome):
            return Bill(data,shop,BytesIO(logo),paper,language,monochrome)
        return BillPreview(root,ui,render,paid,set_print_colour)
    except (ValueError,sqlite3.Error,KeyError,TypeError,OverflowError,OSError,tk.TclError) as ex:
        messagebox.showerror('Print preview',str(ex))
        return None

def receipt_logo():
    """Use the configured or bundled original artwork, including older file names."""
    from PIL import Image
    configured=setting('logo_path')
    names=('AS_Coconut_Traders_Logo.png',
           'AS_Coconut_Traders_Header_Logo.png',
           'Coconut Traders Gold Badge Logo.png',
           'AS Coconut Traders Logo(1).png',
           'AS Coconut Traders Logo.png')
    roots=(DATA, BASE_DIR, Path(sys.executable).resolve().parent)
    candidates=([Path(configured).expanduser()] if configured else [])
    candidates.extend(root/name for root in roots for name in names)
    for candidate in candidates:
        try:
            if candidate.is_file():
                with Image.open(candidate) as img:img.verify()
                return candidate
        except (OSError,ValueError,SyntaxError):
            continue
    raise FileNotFoundError('Original shop logo missing or damaged. Choose the original PNG under Shop Settings.')

def layout_invoice(iid,monochrome=False):
    shop={key:setting(key).strip() for key in ('shop_name','phone','address','website','gstin')}
    return Bill(receipt_data(iid),shop,receipt_logo(),billing_options.paper,
                billing_options.bill_language,monochrome)

def receipt_pdf_render(iid,output,monochrome=False):
    layout_invoice(iid,monochrome).save(output)

def save_invoice_pdf(iid, force=False):
    path=pdf_location(iid)
    if path.is_file() and path.stat().st_size>0 and not force:return path
    fd,tmp=tempfile.mkstemp(prefix='asct_bill_',suffix='.pdf',dir=str(path.parent));os.close(fd)
    temp_path=Path(tmp)
    try:
        receipt_pdf_render(iid,temp_path)
        try:os.replace(str(temp_path),str(path));return path
        except PermissionError:
            alt=path.with_name(path.stem+'_updated_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.pdf')
            os.replace(str(temp_path),str(alt));return alt
    finally:
        if temp_path.exists():temp_path.unlink()

def premium_bill_image(iid):
    return layout_invoice(iid).combined_image()

def whatsapp_bill_image(iid):
    """Temporary colour PNG; permanent invoice archive remains PDF only."""
    im=premium_bill_image(iid)
    out=Path(tempfile.gettempdir())/'AS_Coconut_Traders_WhatsApp'
    out.mkdir(parents=True,exist_ok=True)
    path=out/(safe_folder(receipt_data(iid)['number'])+billing_options.suffix+'.png')
    im.save(path,format='PNG',optimize=True)
    return path

def open_pdf(path):
    if os.name=='nt':os.startfile(str(path))
    else:webbrowser.open(path.as_uri())

def print_copy_pdf(iid):
    """Build a temporary print copy without altering the original colour archive."""
    out=Path(tempfile.gettempdir())/'AS_Coconut_Traders_Print'
    out.mkdir(parents=True,exist_ok=True)
    mode='_Colour_' if billing_options.print_colour else '_BW_'
    prefix=safe_folder(receipt_data(iid)['number'])+billing_options.suffix+mode
    with tempfile.NamedTemporaryFile(dir=out,prefix=prefix,suffix='.pdf',delete=False) as temp:
        target=Path(temp.name)
    try:
        receipt_pdf_render(iid,target,monochrome=not billing_options.print_colour)
        return target
    except Exception:
        target.unlink(missing_ok=True)
        raise

def preview_print_pdf(iid):
    try:open_pdf(print_copy_pdf(iid))
    except Exception as ex:messagebox.showerror('Print preview',str(ex))

def print_pdf(path, iid=None):
    """Send one fresh copy. Only fall back before a job has started."""
    if iid is None:raise ValueError('Invoice ID required for printing')
    colour=billing_options.print_colour
    bill=layout_invoice(iid,monochrome=not colour)
    try:
        asct_printer.print_pages(bill.images(),bill.paper,'ASCT '+bill.number,colour=colour)
    except asct_printer.PrinterUnavailable:
        open_pdf(print_copy_pdf(iid))
        mode=locale.text('Colour' if colour else 'Black & white')
        messagebox.showinfo('Print from PDF',
            f'நேரடியாக அச்சிட முடியவில்லை. PDF-ல் {bill.paper}, {mode}, Actual size தேர்வு செய்து அச்சிடுங்கள்.'
            if billing_options.app_language=='ta' else
            f'Direct printing is unavailable. In the PDF viewer choose {bill.paper}, {mode} and Actual size.')

def open_selected_pdf():
    sel=history_tree.selection()
    if not sel:return messagebox.showinfo('Select invoice','Select invoice from history')
    iid=int(history_tree.item(sel[0])['values'][0])
    try:open_pdf(existing_or_rebuilt_pdf(iid))
    except Exception as ex:messagebox.showerror('PDF error',str(ex))

def print_selected_pdf():
    sel=history_tree.selection()
    if not sel:return messagebox.showinfo('Select invoice','Select invoice from history')
    iid=int(history_tree.item(sel[0])['values'][0])
    try:
        path=existing_or_rebuilt_pdf(iid)
        if confirm_reprint(iid):
            print_pdf(path, iid)
    except Exception as ex:messagebox.showerror('Print error',str(ex))

def print_invoice(iid):
    preview_print_pdf(iid)

def share_invoice_whatsapp(iid):
    """Create a colour PNG and open the customer's WhatsApp chat for manual attachment."""
    inv=con.execute('SELECT i.number,COALESCE(c.phone,""),COALESCE(c.name,"Walk-in Customer") FROM invoices i LEFT JOIN customers c ON c.id=i.customer_id WHERE i.id=?',(iid,)).fetchone()
    if not inv:return messagebox.showerror('Invoice not found','Select a saved invoice.')
    number,phone,name=inv
    try:path=whatsapp_bill_image(iid).resolve()
    except Exception as ex:return messagebox.showerror('WhatsApp image error',str(ex))
    try:
        if os.name=='nt':
            import subprocess
            subprocess.Popen(['explorer.exe','/select,'+str(path)])
        else:webbrowser.open(path.parent.as_uri())
    except Exception as ex:messagebox.showwarning('Image folder',str(ex))
    digits=re.sub(r'\D','',phone or '')
    if len(digits)==10:digits='91'+digits
    if 11<=len(digits)<=15:webbrowser.open('https://wa.me/'+digits)
    try:
        root.clipboard_clear();root.clipboard_append(str(path));root.update()
    except Exception:pass
    messagebox.showinfo('WhatsApp - Colour Bill Image',
        f'Customer: {name}\nBill: {number}\n\nColour PNG selected in File Explorer.\n'
        'In WhatsApp click Attach > Photos & videos, select the PNG image, review and Send.\n\n'
        'Image file path is copied to clipboard.\nNothing is sent automatically.')

# --- V11: Invoice Recycle Bin (30 days) ---
# Only invoices are archived. Customer/product masters are never removed.
RECYCLE_PDFS=DATA/'Recycle_Bin_PDFs'
RECYCLE_PDFS.mkdir(parents=True,exist_ok=True)

PDF_SUFFIXES=('', '_A6_EN','_A6_TA','_A5_EN','_A5_TA')

def archived_files(iid,data,original,trashed):
    # A pre-upgrade archive has a single pair of paths. Later archives may
    # also have size and language variants of the same invoice number.
    if trashed:yield Path(original),Path(trashed)
    for suffix in data.get('pdf_variants',[]):
        if suffix not in PDF_SUFFIXES:continue
        name=safe_folder(data['invoice'][1])+suffix+'.pdf'
        yield Path(original).with_name(name), RECYCLE_PDFS/f'{iid}_{name}'

def recycle_invoice(iid):
    inv=con.execute('SELECT * FROM invoices WHERE id=?',(iid,)).fetchone()
    if not inv:raise ValueError('Invoice not found or already deleted')
    name=con.execute('SELECT name FROM customers WHERE id=?',(inv[2],)).fetchone() if inv[2] else None
    items=rows('SELECT * FROM invoice_items WHERE invoice_id=?',(iid,))
    payments=rows('SELECT * FROM payments WHERE invoice_id=?',(iid,))
    # Match by invoice number AND customer to avoid touching unrelated advances.
    linked_advances=rows('SELECT * FROM customer_payments WHERE customer_id=? AND reference=?',
                         (inv[2],'Advance received with '+inv[1])) if inv[2] is not None else []
    original=pdf_location(iid)
    variants=[suffix for suffix in PDF_SUFFIXES if suffix!=billing_options.suffix and
              original.with_name(safe_folder(inv[1])+suffix+'.pdf').is_file()]
    data={'invoice':inv,'items':items,'payments':payments,'linked_advances':linked_advances,'pdf_variants':variants}
    data['sale_costs']=dict(con.execute('SELECT sc.item_id,sc.unit_cost FROM sale_costs sc JOIN invoice_items ii ON ii.id=sc.item_id WHERE ii.invoice_id=?',(iid,)))
    payload=json.dumps(data,ensure_ascii=False)
    trashed=RECYCLE_PDFS/(f'{iid}_'+original.name)
    now=datetime.now()
    archived=con.execute('SELECT invoice_number FROM deleted_invoices WHERE invoice_id=?',(iid,)).fetchone()
    if archived:
        if archived[0] == inv[1]:
            raise ValueError('This invoice already has a matching recycle-bin record. No changes made; please restore or permanently delete the archived record first.')
        # Different invoice number: a legacy orphan archive reused this SQLite ID.
        # Move it intact into an audit table before creating the current archive.
        with con:
            old_archive=con.execute('SELECT invoice_id,invoice_number,customer_name,deleted_at,expires_at,payload,pdf_original,pdf_trashed FROM deleted_invoices WHERE invoice_id=?',(iid,)).fetchone()
            con.execute('''INSERT INTO archived_invoice_conflicts(original_invoice_id,invoice_number,customer_name,deleted_at,expires_at,payload,pdf_original,pdf_trashed,moved_at)
                           VALUES(?,?,?,?,?,?,?,?,?)''',(*old_archive,datetime.now().isoformat(timespec='seconds')))
            con.execute('DELETE FROM deleted_invoices WHERE invoice_id=?',(iid,))
    with con:
        con.execute('INSERT INTO deleted_invoices(invoice_id,invoice_number,customer_name,deleted_at,expires_at,payload,pdf_original,pdf_trashed) VALUES(?,?,?,?,?,?,?,?)',
                    (iid,inv[1],name[0] if name else 'Walk-in Customer',now.isoformat(timespec='seconds'),(now+timedelta(days=30)).isoformat(timespec='seconds'),payload,str(original),str(trashed) if original.is_file() else ''))
        for item in items:
            if item[2] is not None:
                revise_stock('sale',item[0],item[2],-item[4])
        con.execute('DELETE FROM payments WHERE invoice_id=?',(iid,))
        if linked_advances:
            con.executemany('DELETE FROM customer_payments WHERE id=?',[(a[0],) for a in linked_advances])
        con.execute('DELETE FROM invoice_items WHERE invoice_id=?',(iid,))
        con.execute('DELETE FROM invoices WHERE id=?',(iid,))
    for source,target in archived_files(iid,data,original,trashed if original.is_file() else ''):
        try:shutil.move(str(source),str(target))
        except OSError as ex:messagebox.showwarning('PDF move failed',f'Invoice was archived, but PDF could not be moved: {ex}')

def restore_invoice(iid):
    record=con.execute('SELECT payload,pdf_original,pdf_trashed FROM deleted_invoices WHERE invoice_id=?',(iid,)).fetchone()
    if not record:raise ValueError('Invoice not found in Recycle Bin')
    data=json.loads(record[0]);inv=data['invoice']
    if con.execute('SELECT 1 FROM invoices WHERE id=? OR number=?',(iid,inv[1])).fetchone():
        raise ValueError('An invoice with this ID or number already exists; restore cancelled')
    def restore_child(table,row):
        # SQLite can reuse child IDs when the latest invoice is archived.
        # Keep a free ID or have SQLite allocate a fresh one on conflict.
        if con.execute(f'SELECT 1 FROM {table} WHERE id=?',(row[0],)).fetchone():
            row=[None,*row[1:]]
        return con.execute(f'INSERT INTO {table} VALUES('+','.join('?'*len(row))+')',row).lastrowid

    with con:
        if len(inv)==9:inv=[*inv,0,0]  # Archives saved before opening balances.
        con.execute('INSERT INTO invoices VALUES('+','.join('?'*len(inv))+')',inv)
        for item in data['items']:
            item_id=restore_child('invoice_items',item)
            cost=data.get('sale_costs',{}).get(str(item[0]))
            if cost is not None:con.execute('INSERT INTO sale_costs VALUES(?,?)',(item_id,cost))
            if item[2] is not None:
                # Check and deduct per line atomically, including repeated products.
                post_sale_stock(item_id,item[2],item[4],inv[3])
        for payment in data['payments']:
            restore_child('payments',payment)
        for advance_payment in data.get('linked_advances',[]):
            restore_child('customer_payments',advance_payment)
        con.execute('DELETE FROM deleted_invoices WHERE invoice_id=?',(iid,))
    for target,source in archived_files(iid,data,record[1],record[2]):
        try:
            target.parent.mkdir(parents=True,exist_ok=True)
            if source.is_file() and not target.exists():shutil.move(str(source),str(target))
        except OSError as ex:messagebox.showwarning('PDF restore',f'Invoice restored, but PDF move failed: {ex}')

def permanently_delete_invoice(iid):
    record=con.execute('SELECT payload,pdf_original,pdf_trashed FROM deleted_invoices WHERE invoice_id=?',(iid,)).fetchone()
    if not record:raise ValueError('Archived invoice not found')
    with con:con.execute('DELETE FROM deleted_invoices WHERE invoice_id=?',(iid,))
    for _,source in archived_files(iid,json.loads(record[0]),record[1],record[2]):
        try:source.unlink(missing_ok=True)
        except OSError:pass

def purge_expired_recycle():
    expired=rows('SELECT invoice_id FROM deleted_invoices WHERE expires_at<=?',(datetime.now().isoformat(timespec='seconds'),))
    for (iid,) in expired:permanently_delete_invoice(iid)

recycle_tab=tabs['Recycle Bin']
ttk.Label(recycle_tab,text='Deleted Invoices — 30-Day Recycle Bin',font=ui.font(22,'bold'),foreground=GREEN).pack(anchor='w',padx=12,pady=(12,4))
ttk.Label(recycle_tab,text='Deleted bills are excluded from sales and customer balances. Restore within 30 days; expired bills are purged when software starts.').pack(anchor='w',padx=12,pady=(0,10))
# Reserve the bottom of the tab for actions BEFORE packing the expanding invoice list.
# This keeps action buttons visible at Windows display scaling and smaller heights.
recycle_actions=ttk.Frame(recycle_tab)
recycle_actions.pack(side='bottom',fill='x',padx=12,pady=(8,12))
recycle_tree=table(recycle_tab,('Invoice ID','Invoice No','Customer','Deleted On','Auto Delete On'))
def refresh_recycle():
    fill(recycle_tree,rows('SELECT invoice_id,invoice_number,customer_name,deleted_at,expires_at FROM deleted_invoices ORDER BY deleted_at DESC'))
def selected_recycle_id():
    sel=recycle_tree.selection()
    if not sel:
        messagebox.showinfo('Select deleted bill','Select an invoice from Recycle Bin first.')
        return None
    return int(recycle_tree.item(sel[0])['values'][0])
def delete_bill_confirmed(iid):
    rec=con.execute('SELECT number,total FROM invoices WHERE id=?',(iid,)).fetchone()
    if not rec:return messagebox.showerror('Not found','Invoice no longer exists')
    if not messagebox.askyesno('Move bill to Recycle Bin',f'Invoice: {rec[0]}\nAmount: {money(rec[1])}\n\nMove this bill to Recycle Bin for 30 days?\nThis reverses its sale, payments, linked extra advances and product stock.\n\nYou can restore it from Recycle Bin.'):
        return
    try:
        recycle_invoice(iid);refresh_all();refresh_recycle()
        messagebox.showinfo('Moved to Recycle Bin','Invoice archived for 30 days. Restore it from Recycle Bin if needed.')
    except Exception as ex:messagebox.showerror('Delete error',str(ex))
def delete_history_invoice():
    selections=history_tree.selection()
    if not selections:
        return messagebox.showinfo('Select bills','Select one or more invoices. Use Ctrl+Click or Shift+Click to select multiple rows.')
    ids=[]
    for item in selections:
        vals=history_tree.item(item,'values')
        if vals:
            ids.append(int(vals[0]))
    ids=list(dict.fromkeys(ids))
    if not ids:return
    if len(ids)==1:
        return delete_bill_confirmed(ids[0])
    placeholders=','.join('?' for _ in ids)
    records=rows(f'SELECT id,number,total FROM invoices WHERE id IN ({placeholders})',ids)
    if len(records)!=len(ids):
        return messagebox.showerror('Selection changed','Some selected invoices no longer exist. Refresh and select again.')
    total=sum(float(r[2]) for r in records)
    if not messagebox.askyesno('Move multiple bills to Recycle Bin',
        f'Selected invoices: {len(records)}\nTotal invoice value: {money(total)}\n\n'
        'Move ALL selected bills to the 30-day Recycle Bin?\n'
        'This reverses the associated stock, invoice payments and linked advances.\n'
        'You can restore each invoice from Recycle Bin.'):
        return
    completed=[]
    try:
        # Take a consistent SQLite backup before modifying multiple invoices.
        backup_dir=DATA/'Backups'
        backup_dir.mkdir(parents=True,exist_ok=True)
        backup_path=backup_dir/('Before_Multi_Bill_Delete_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.db')
        verified_backup(backup_path)
        for iid in ids:
            recycle_invoice(iid)
            completed.append(iid)
    except Exception as ex:
        refresh_all()
        refresh_recycle()
        return messagebox.showerror('Bulk delete interrupted',
            f'Moved {len(completed)} of {len(ids)} bills to Recycle Bin.\n'
            f'Other bills were not deleted.\n\nError: {ex}\n\n'
            f'Pre-delete database backup: {backup_path if "backup_path" in locals() else "Not created"}')
    refresh_all()
    refresh_recycle()
    messagebox.showinfo('Bulk delete complete',
        f'{len(completed)} selected bills moved to Recycle Bin.\n'
        f'Pre-delete database backup: {backup_path}')

def delete_dashboard_invoice():
    sel=recent_tree.selection()
    if not sel:return messagebox.showinfo('Select bill','Select an invoice from Recent Invoices first')
    number=recent_tree.item(sel[0])['values'][0]
    row=con.execute('SELECT id FROM invoices WHERE number=?',(number,)).fetchone()
    if row:delete_bill_confirmed(row[0])
def restore_selected_invoice():
    iid=selected_recycle_id()
    if iid is None:return
    if not messagebox.askyesno('Restore invoice','Restore this bill, its payments and its inventory movements?'):return
    try:
        restore_invoice(iid);refresh_all();refresh_recycle()
        messagebox.showinfo('Restored','Invoice restored to Payments & History.')
    except Exception as ex:messagebox.showerror('Restore error',str(ex))
def permanently_delete_selected():
    iid=selected_recycle_id()
    if iid is None:return
    if not messagebox.askyesno('PERMANENT DELETE','This permanently deletes the archived bill and its recycled PDF. It cannot be recovered without a database backup. Continue?'):return
    if not messagebox.askyesno('Final confirmation','Are you absolutely sure? This action cannot be undone.'):return
    try:permanently_delete_invoice(iid);refresh_recycle()
    except Exception as ex:messagebox.showerror('Delete error',str(ex))
ttk.Button(recycle_actions,text='Restore Selected Bill',command=restore_selected_invoice).pack(side='left',padx=5)
ttk.Button(recycle_actions,text='PERMANENT DELETE',command=permanently_delete_selected).pack(side='left',padx=5)
def empty_recycle_bin():
    archived=rows('SELECT invoice_id FROM deleted_invoices')
    if not archived:
        return messagebox.showinfo('Recycle Bin','Recycle Bin is already empty.')
    count=len(archived)
    if not messagebox.askyesno('EMPTY RECYCLE BIN',f'Permanently delete ALL {count} archived bills and their recycled PDFs?\n\nThis cannot be undone without a database backup.'):
        return
    if not messagebox.askyesno('FINAL CONFIRMATION',f'Confirm permanent deletion of all {count} archived bills?'):
        return
    try:
        for (iid,) in archived:
            permanently_delete_invoice(iid)
        refresh_recycle()
        messagebox.showinfo('Recycle Bin',f'{count} archived bill(s) permanently deleted.')
    except Exception as ex:
        refresh_recycle()
        messagebox.showerror('Delete error',str(ex))

ttk.Button(recycle_actions,text='EMPTY RECYCLE BIN',command=empty_recycle_bin).pack(side='left',padx=5)
ttk.Button(recycle_actions,text='Refresh',command=refresh_recycle).pack(side='left',padx=5)

# V53: Easy operations. New UI features operate on the same existing database.
# No database reset, replacement or destructive migration is performed.
BACKUP_DIR=DATA/'Automatic_Backups'
BACKUP_DIR.mkdir(parents=True,exist_ok=True)
def automatic_backup(force=False):
    day=datetime.now().strftime('%Y%m%d')
    dest=BACKUP_DIR/f'ASCT_{day}.db'
    if dest.exists() and not force:return dest
    if force:dest=BACKUP_DIR/f'ASCT_{datetime.now():%Y%m%d_%H%M%S_%f}.db'
    return verified_backup(dest)
try:automatic_backup()
except Exception as backup_error:
    root.after(500,lambda error=str(backup_error):messagebox.showwarning('Automatic backup failed',error))

# Only one inline editor may exist.  Editing must update the cart model,
# not merely the Treeview text, and must dispose of old Entry overlays.
_active_cart_editor = {'widget': None, 'finish': None}
def edit_bill_cell(event):
    # Close any previous edit before locating the newly clicked cell.
    previous = _active_cart_editor.get('finish')
    if previous:
        previous(save=True)
    item = cart_tree.identify_row(event.y)
    col = cart_tree.identify_column(event.x)
    if not item or col not in ('#2', '#3'):
        return
    bbox = cart_tree.bbox(item, col)
    if not bbox:
        return
    index = cart_tree.index(item)
    if index >= len(cart):
        return
    key = 'qty' if col == '#2' else 'rate'
    record = cart[index]
    px, py, w, h = bbox
    editor = ttk.Entry(cart_tree)
    editor.place(x=px, y=py, width=w, height=h)
    editor.insert(0, f"{record[key]:g}")
    editor.select_range(0, 'end')
    editor.focus_set()
    closed = [False]
    def finish(save=True):
        if closed[0]:
            return True
        if save:
            try:
                value = num(editor.get().strip())
                if key == 'qty':
                    if value <= 0:
                        raise ValueError('Quantity must be greater than zero')
                    if record['name'] == 'Packing Bag' and not value.is_integer():
                        raise ValueError('Packing Bag quantity must be a whole number')
                    current = con.execute('SELECT stock FROM products WHERE id=?', (record['pid'],)).fetchone()
                    available = float(current[0]) if current else 0
                    other = sum(r['qty'] for i, r in enumerate(cart) if i != index and r['pid'] == record['pid'])
                    if value + other > available + 1e-8:
                        raise ValueError(f'Insufficient stock: {available:g} available')
                if value<=0:raise ValueError('Enter a positive quantity and rate.')
                updated={**record,key:value}
                updated['total']=line_amount(updated['qty'],updated['rate'],updated['tax'])
                record.update(updated)
            except ValueError as ex:
                messagebox.showerror('Edit item', str(ex), parent=root)
                if editor.winfo_exists():
                    editor.focus_set()
                return False
        closed[0] = True
        _active_cart_editor['widget'] = None
        _active_cart_editor['finish'] = None
        if editor.winfo_exists():
            editor.destroy()
        if save:
            render_cart()
        return True
    _active_cart_editor['widget'] = editor
    _active_cart_editor['finish'] = finish
    def on_enter(event):
        finish(save=True)
        return 'break'
    def on_escape(event):
        finish(save=False)
        return 'break'
    def on_focus_out(event):
        # Defer so clicking another editable cell can commit the old edit first.
        if not closed[0]:
            editor.after_idle(lambda: finish(save=True) if not closed[0] else None)
    editor.bind('<Return>', on_enter)
    editor.bind('<KP_Enter>', on_enter)
    editor.bind('<Escape>', on_escape)
    editor.bind('<FocusOut>', on_focus_out)
cart_tree.bind('<Double-1>', edit_bill_cell)

def edit_stock_cell(event):
    item=product_tree.identify_row(event.y)
    column=product_tree.identify_column(event.x)
    if not item or column not in ('#4','#5','#6'):return
    vals=product_tree.item(item,'values')
    if not vals:return
    pid=product_display_id_map.get(int(vals[0]))
    if pid is None:return
    name=vals[1]
    field={'#4':'stock','#5':'cost','#6':'rate'}[column]
    old=float(con.execute(f'SELECT {field} FROM products WHERE id=?',(pid,)).fetchone()[0])
    dialog=tk.Toplevel(root);dialog.title('Edit '+name);dialog.transient(root);dialog.grab_set();dialog.resizable(False,False)
    box=ttk.Frame(dialog,padding=18);box.pack()
    ttk.Label(box,text=f'{name} · {field.title()}',font=ui.font(18,'bold')).pack(anchor='w',pady=4)
    ttk.Label(box,text=f'Current value: {old:g}').pack(anchor='w')
    inp=ttk.Entry(box,width=25);inp.insert(0,str(old));inp.pack(pady=7);inp.focus_set();inp.select_range(0,'end')
    mode=tk.StringVar(value='correct')
    if field=='stock':
        ttk.Radiobutton(box,text='Correct final stock (=)',variable=mode,value='correct').pack(anchor='w')
        ttk.Radiobutton(box,text='Add received stock (+)',variable=mode,value='add').pack(anchor='w')
    ttk.Label(box,text='Reason (required for stock)').pack(anchor='w',pady=(7,0))
    reason=ttk.Entry(box,width=38);reason.pack(pady=5)
    def apply():
        try:
            entered=num(inp.get());new=round(old+entered if field=='stock' and mode.get()=='add' else entered,4)
            if field=='stock':
                check_bag_count(name,entered)
                check_bag_count(name,new)
                if not reason.get().strip():raise ValueError('Enter a stock adjustment reason')
            if not messagebox.askyesno('Confirm change',f'{name}\n{field}: {old:g} -> {new:g}\n\nSave change?',parent=dialog):return
            automatic_backup(force=True)
            with con:
                if not con.execute(f'UPDATE products SET {field}=? WHERE id=? AND {field}=?',(new,pid,old)).rowcount:
                    raise ValueError(stock_conflict)
                if field=='stock':con.execute('INSERT INTO stock_adjustments(product_id,created,old_stock,new_stock,difference,reason) VALUES(?,?,?,?,?,?)',(pid,datetime.now().isoformat(timespec='seconds'),old,new,round(new-old,4),reason.get().strip()))
                if field=='rate':con.execute('INSERT INTO daily_rates(product_id,changed,rate) VALUES(?,?,?)',(pid,datetime.now().isoformat(timespec='seconds'),new))
            dialog.destroy();refresh_all()
        except (ValueError,sqlite3.Error,OSError) as ex:messagebox.showerror('Update failed',str(ex),parent=dialog)
    ttk.Button(box,text='Save change',command=apply).pack(pady=8)
    dialog.bind('<Return>',lambda e:apply());dialog.bind('<Escape>',lambda e:dialog.destroy())
    locale.walk(dialog)
product_tree.bind('<Double-1>',edit_stock_cell)

def filter_bill_customers(*_):
    term=customer_search.get().strip().casefold()
    choices=rows('SELECT id,name,COALESCE(phone,"") FROM customers ORDER BY name')
    matches=[f'{cid} | {name}' for cid,name,phone in choices if term in name.casefold() or term in phone.casefold()]
    bill_customer.configure(values=['Walk-in']+matches)
    if term and bill_customer.get() not in matches:bill_customer.set('')
    if not term and not bill_customer.get():bill_customer.set('Walk-in')
    refresh_account_preview()

def choose_bill_match(event):
    choices=bill_customer['values']
    if len(choices)==2:
        bill_customer.set(choices[1])
        refresh_account_preview()
        bill_product.focus_set()
    else:
        bill_customer.focus_set()
        bill_customer.event_generate('<Down>')
customer_search.trace_add('write',filter_bill_customers)
bill_search.bind('<Return>',choose_bill_match)

DRAFT_FILE=DATA/'current_bill_draft.json'
active_draft=None
active_hold=None
_missing_hold='Held bill not found. Check the list before continuing.'
_bill_errors=(OSError,ValueError,KeyError,TypeError,OverflowError,sqlite3.Error)

def _bill_snapshot():
    editor=_active_cart_editor.get('finish')
    if editor and not editor():return
    validate_cart(cart)
    bill_calendar.rollover()
    day=parse_bill_date(bill_date.get())
    currency(paid_text.get() or '0')
    if not bill_customer.get():raise ValueError('Select a customer or Walk-in.')
    return {'customer_id':combo_id(bill_customer.get()),'method':bill_method.get(),'bill_date':day.isoformat(),
            'paid':bill_paid.get(),'cart':cart,'saved':datetime.now().isoformat(timespec='microseconds')}

def _validated_snapshot(data):
    # Validate before displacing any in-progress work. Held bills never reserve stock.
    if not isinstance(data,dict):raise ValueError('Invalid draft file.')
    draft=data['cart']
    validate_cart(draft)
    day=parse_bill_date(data.get('bill_date',datetime.now().date().isoformat()))
    cid=data.get('customer_id')
    customer='Walk-in'
    if cid:
        r=con.execute('SELECT name FROM customers WHERE id=?',(cid,)).fetchone()
        if not r:raise ValueError('The customer in this draft no longer exists.')
        customer=f'{cid} | {r[0]}'
    method=data.get('method','Cash')
    if method not in bill_method.codes:raise ValueError('Unknown payment method.')
    amount=currency(data.get('paid') or '0')
    return draft,day,customer,method,amount

def _restore_snapshot(snapshot,hold_id=None,draft_id=None):
    global active_draft,active_hold
    draft,day,customer,method,amount=snapshot
    editor=_active_cart_editor.get('finish')
    if editor:editor(save=False)
    active_draft,active_hold=draft_id,hold_id
    cart[:]=draft
    reset_bag_entry()
    bill_date.set(day.isoformat())
    customer_search.set('')
    bill_customer.set(customer)
    bill_method.set(method)
    paid_text.set(str(amount))
    render_cart()

def _finish_draft():
    global active_draft
    if active_draft:
        try:
            if DRAFT_FILE.exists() and json.loads(DRAFT_FILE.read_text(encoding='utf-8')).get('saved')==active_draft:
                DRAFT_FILE.unlink()
        except (OSError,ValueError,AttributeError):
            messagebox.showwarning('Bill saved','The draft could not be cleared. Do not enter this bill twice.')
    active_draft=None

def _new_cart():
    global active_hold
    cart.clear()
    active_hold=None
    reset_bag_entry()
    _finish_draft()
    bill_calendar.today()
    paid_text.set('0')
    bill_method.set('Cash')
    bill_customer.set('Walk-in')
    customer_search.set('')
    render_cart()
    _show_hold_count()

def save_bill_draft():
    global active_draft
    try:
        payload=_bill_snapshot()
        if not payload:return
        if active_hold is not None:
            _write_hold(payload)
        else:
            if DRAFT_FILE.exists() and not messagebox.askyesno('Replace draft','Replace the saved draft with this bill?'):return
            tmp=DRAFT_FILE.with_suffix('.tmp')
            tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
            tmp.replace(DRAFT_FILE)
            active_draft=payload['saved']
        messagebox.showinfo('Draft saved','Bill saved locally. Stock and balances are unchanged.')
        return True
    except _bill_errors as ex:
        messagebox.showerror('Draft error',str(ex))

def resume_bill_draft():
    if not DRAFT_FILE.exists():return messagebox.showinfo('Draft','No saved draft found.')
    try:
        data=json.loads(DRAFT_FILE.read_text(encoding='utf-8'))
        snapshot=_validated_snapshot(data)
        if active_hold is not None:
            if not _park_before_switch():return
        elif cart and not messagebox.askyesno('Resume draft','Replace the current unsaved bill with the saved draft?'):return
        _restore_snapshot(snapshot,draft_id=data.get('saved'))
        messagebox.showinfo('Draft resumed','Review rates and quantities before saving.')
    except _bill_errors as ex:messagebox.showerror('Draft error',str(ex))

def _show_hold_count():
    count=con.execute('SELECT COUNT(*) FROM held_bills').fetchone()[0]
    held_button.set(text=f'Held ({count})')

def _write_hold(data):
    fields=(data['saved'],data['customer_id'],data['bill_date'],cart_total(),json.dumps(data,ensure_ascii=False))
    with con:
        if active_hold is None:
            return con.execute('INSERT INTO held_bills(saved,customer_id,day,total,payload) VALUES(?,?,?,?,?)',fields).lastrowid
        updated=con.execute('UPDATE held_bills SET saved=?,customer_id=?,day=?,total=?,payload=? WHERE id=?',
                            (*fields,active_hold))
        if updated.rowcount!=1:raise ValueError(_missing_hold)
    return active_hold

def hold_current_bill():
    try:
        payload=_bill_snapshot()
        if not payload:return
        number=_write_hold(payload)
    except _bill_errors as ex:
        messagebox.showerror('Held bills',str(ex))
        return
    _new_cart()
    bill_search.focus_set()
    return number

def _park_before_switch():
    if not cart:return True
    if messagebox.askyesno('Held bills','Hold the current bill before opening the selected one?',default='no'):
        return hold_current_bill() is not None
    return False

def resume_held_bill(number):
    if active_hold==number:
        messagebox.showinfo('Held bills','This bill is already open.')
        return
    try:
        row=con.execute('SELECT payload FROM held_bills WHERE id=?',(number,)).fetchone()
        if not row:raise ValueError(_missing_hold)
        snapshot=_validated_snapshot(json.loads(row[0]))
        if not _park_before_switch():return
        _restore_snapshot(snapshot,hold_id=number)
        return True
    except _bill_errors as ex:messagebox.showerror('Held bills',str(ex))

def discard_held_bill(number):
    if active_hold==number:
        messagebox.showwarning('Held bills','Finish or clear the open bill before discarding its saved copy.')
        return
    try:
        row=con.execute('SELECT c.name,h.total FROM held_bills h LEFT JOIN customers c ON c.id=h.customer_id WHERE h.id=?',(number,)).fetchone()
        if not row:raise ValueError(_missing_hold)
        title=locale.text('Delete held bill?')
        who=row[0] or locale.text('Walk-in')
        if not messagebox.askyesno(title,f'{title}\n\n#{number}   ·   {who}   ·   {money(row[1])}',default='no',icon='warning'):return
        with con:
            if con.execute('DELETE FROM held_bills WHERE id=?',(number,)).rowcount!=1:raise ValueError(_missing_hold)
        _show_hold_count()
        return True
    except (sqlite3.Error,ValueError) as ex:messagebox.showerror('Held bills',str(ex))

def open_held_bills():
    def load():
        return rows('''SELECT h.id,c.name,h.day,h.saved,h.total FROM held_bills h
                       LEFT JOIN customers c ON c.id=h.customer_id ORDER BY h.saved DESC,h.id DESC''')
    if not con.execute('SELECT 1 FROM held_bills LIMIT 1').fetchone():
        messagebox.showinfo('Held bills','No held bills. Use Hold on a new bill to continue it later.')
        return
    return show_held_bills(root,ui,load,resume_held_bill,discard_held_bill)

def save_and_print():
    iid=create_invoice(open_output=False)
    if iid is not None:
        try:print_pdf(existing_or_rebuilt_pdf(iid),iid)
        except Exception as ex:messagebox.showwarning('Bill saved; print failed',str(ex))

def share_last_bill_quick():
    if last_saved_invoice_id is None:
        return messagebox.showinfo('WhatsApp','Save a bill first, then share its colour image.')
    share_invoice_whatsapp(last_saved_invoice_id)

# Payment shortcut: open the existing customer ledger rather than duplicating payment logic.
def quick_customer_payment():
    cid=combo_id(bill_customer.get())
    if not cid:return messagebox.showinfo('Select customer','Select a customer in New Bill first.')
    r=con.execute('SELECT name FROM customers WHERE id=?',(cid,)).fetchone()
    if not r:return
    nb.select(tab_pages['Customer Ledger'])
    ledger_customer.set(f'{cid} | {r[0]}')
    refresh_ledger();refresh_account_payment_history();ledger_amount.focus_set()
# Low stock thresholds are UI-only alerts; they do not alter inventory.
low_stock_bar=ttk.Frame(tabs['Products & Stock']);low_stock_bar.pack(fill='x',padx=10,pady=3)
low_stock_text=tk.StringVar()
low_label=ttk.Label(low_stock_bar,textvariable=low_stock_text,foreground='#A14D13')
low_label.pack(side='left')
locale.watch(low_label,low_stock_text)
low_stock_threshold=tk.StringVar(value='10')
ttk.Label(low_stock_bar,text='Alert below:').pack(side='left',padx=(18,4))
ttk.Entry(low_stock_bar,textvariable=low_stock_threshold,width=8).pack(side='left')
def show_low_stock():
    try:limit=num(low_stock_threshold.get())
    except ValueError:return messagebox.showerror('Threshold','Enter a valid quantity')
    data=rows("SELECT name,unit,stock FROM products WHERE active=1 AND stock<? ORDER BY stock,name",(limit,))
    low_stock_text.set(f'Low stock items: {len(data)} (below {limit:g} in each product unit)')
    messagebox.showinfo('Low stock', '\n'.join(f'{n}: {q:g} {u}' for n,u,q in data) if data else 'No products below threshold')
ttk.Button(low_stock_bar,text='Check low stock',style='Soft.TButton',command=show_low_stock).pack(side='left',padx=8)

# Daily closing report: sales, cash collection, expenses, and inventory movements.
closing_frame=ttk.LabelFrame(tabs['Reports & Backup'],text='Daily Closing Report',padding=8)
closing_frame.pack(fill='x',padx=10,pady=6)
def closing_now():
    from datetime import timezone
    return datetime.now(timezone(timedelta(hours=5,minutes=30)))

def selected_closing_day():
    try:
        return datetime.strptime(closing_date.get().strip(),'%Y-%m-%d').date().isoformat()
    except ValueError:
        raise ValueError('Enter a valid closing date in YYYY-MM-DD format.') from None

closing_date=tk.StringVar(value=closing_now().date().isoformat())
ttk.Label(closing_frame,text='Date YYYY-MM-DD').pack(side='left',padx=5)
ttk.Entry(closing_frame,textvariable=closing_date,width=15).pack(side='left')

def daily_closing_totals(day):
    # invoices.paid is a running balance. Payment rows already include the
    # amount collected at the counter, and are dated on the day of receipt.
    sales,bills=con.execute('SELECT COALESCE(SUM(total),0),COUNT(*) FROM invoices WHERE substr(created,1,10)=?',(day,)).fetchone()
    purchase,initial=con.execute('SELECT COALESCE(SUM(amount),0),COALESCE(SUM(paid),0) FROM purchases WHERE substr(created,1,10)=?',(day,)).fetchone()
    def amount(table):
        return con.execute(f'SELECT COALESCE(SUM(amount),0) FROM {table} WHERE substr(created,1,10)=?',(day,)).fetchone()[0]
    invoice=amount('payments')
    account=amount('customer_payments')
    supplier=initial+amount('supplier_payments')
    expenses=amount('expenses')
    return {'Bills':bills, 'Sales':sales, 'Invoice payments':invoice,
            'Customer account receipts':account, 'Total collection':invoice+account,
            'Purchases':purchase, 'Supplier payments':supplier, 'Expenses':expenses,
            'Net receipts less supplier payments and expenses':invoice+account-supplier-expenses}

def closing_report():
    try:
        day=selected_closing_day()
        automatic_backup(force=True)
        summary=daily_closing_totals(day)
        stock=stock_register_rows(day)
        details='\n'.join(f'{key}   {money(value)}' for key,value in summary.items() if key!='Bills')
        messagebox.showinfo('Daily closing '+day,f"{summary['Bills']} bills\n{details}\n\nIncludes all payment methods. Net receipts are separate from profit.")
        if messagebox.askyesno('Export closing report','Export daily closing and product stock as CSV?'):
            dest=filedialog.asksaveasfilename(defaultextension='.csv',initialfile=f'ASCT_Closing_{day}.csv',filetypes=[('CSV','*.csv')])
            if dest:
                with open(dest,'w',newline='',encoding='utf-8-sig') as fp:
                    writer=csv.writer(fp)
                    writer.writerow(['Date',day])
                    writer.writerows((label,round(val,2)) for label,val in summary.items())
                    writer.writerow([])
                    writer.writerow(['Product','Unit','Opening','Stock IN','Stock OUT','Closing'])
                    writer.writerows(stock)
    except (ValueError,OSError,RuntimeError,sqlite3.Error) as exc:
        messagebox.showerror('Daily closing failed',str(exc))
ttk.Button(closing_frame,text='VIEW / EXPORT DAILY CLOSING',command=closing_report).pack(side='left',padx=9)

# V61: Owner-only daily close. Never modifies financial or inventory records.
OWNER_WHATSAPP='919361866945'
CLOSING_DIR=DATA/'Daily_Closing_Reports'
CLOSING_DIR.mkdir(parents=True,exist_ok=True)

def v63_amount(value):
    return 'Rs '+format(float(value or 0),',.2f')

def v63_quantity(value):
    return format(float(value or 0),'.4f').rstrip('0').rstrip('.') or '0'

def v63_report(day):
    if datetime.strptime(day,'%Y-%m-%d').date().isoformat()!=day:
        raise ValueError('Use a date in YYYY-MM-DD format.')
    totals=daily_closing_totals(day)
    sections=[['🌴 AS COCONUT TRADERS | '+day,'DAILY BUSINESS CLOSING REPORT (OWNER ONLY)']]
    sections.append([f"{totals['Bills']} bills | Sales {v63_amount(totals['Sales'])}",
        'Invoice payments '+v63_amount(totals['Invoice payments'])+' | Account receipts '+v63_amount(totals['Customer account receipts']),
        'Total recorded collection '+v63_amount(totals['Total collection']),
        'Purchases '+v63_amount(totals['Purchases'])+' | Supplier payments '+v63_amount(totals['Supplier payments']),
        'Expenses '+v63_amount(totals['Expenses'])])
    methods=rows('''SELECT COALESCE(NULLIF(TRIM(method),''),'Unspecified') AS mode,SUM(amount)
        FROM (SELECT method,amount FROM payments WHERE substr(created,1,10)=?
              UNION ALL SELECT method,amount FROM customer_payments WHERE substr(created,1,10)=?)
        GROUP BY mode ORDER BY mode''',(day,day))
    if methods:
        sections[1].append(' | '.join(f'{mode} {v63_amount(amount)}' for mode,amount in methods))

    # Historical balances include the account opening and only events up to
    # the requested day, even if an invoice has since been paid in full.
    customer_rows=rows('''WITH events(cid,dt,sale,receipt,opening) AS (
          SELECT customer_id,substr(created,1,10),total,0,0 FROM invoices
          UNION ALL SELECT i.customer_id,substr(p.created,1,10),0,p.amount,0
            FROM payments p JOIN invoices i ON i.id=p.invoice_id
          UNION ALL SELECT customer_id,substr(created,1,10),0,amount,0 FROM customer_payments
          UNION ALL SELECT customer_id,'',0,0,amount FROM customer_opening_balances
        )
        SELECT cid,COALESCE(c.name,'Walk-in'),
          SUM(CASE WHEN dt=? THEN sale ELSE 0 END),
          SUM(CASE WHEN dt=? THEN receipt ELSE 0 END),
          ROUND(SUM(opening+sale-receipt),2)
        FROM events LEFT JOIN customers c ON c.id=cid
        WHERE dt<=? GROUP BY cid ORDER BY c.name COLLATE NOCASE,cid''',(day,day,day))

    by_customer={}
    products={}
    for cid,name,unit,qty,amount in rows('''SELECT i.customer_id,ii.description,
          COALESCE(p.unit,''),SUM(ii.qty),SUM(ii.line_total)
        FROM invoice_items ii JOIN invoices i ON i.id=ii.invoice_id
        LEFT JOIN products p ON p.id=ii.product_id WHERE substr(i.created,1,10)=?
        GROUP BY i.customer_id,ii.description,p.unit ORDER BY ii.description,p.unit,i.customer_id''',(day,)):
        by_customer.setdefault(cid,[]).append(f'  {name} {v63_quantity(qty)} {unit}  {v63_amount(amount)}')
        old_qty,old_amount=products.get((name,unit),(0,0))
        products[name,unit]=(old_qty+qty,old_amount+amount)

    customers=['1. CUSTOMER SALES AND RECEIPTS']
    balances=['2. CUSTOMER PENDING AND ADVANCES']
    total_due=total_adv=0
    for cid,name,sales,received,net in customer_rows:
        if cid in by_customer or sales or received:
            customers.append(f'{name} | Bill {v63_amount(sales)} | Collected {v63_amount(received)}')
            customers.extend(by_customer.get(cid,[]))
        if net>0:
            total_due+=net
            balances.append(f'{name} pending {v63_amount(net)}')
        elif net<0:
            total_adv-=net
            balances.append(f'{name} advance {v63_amount(-net)}')
    if len(customers)==1:customers.append('No customer activity')
    balances.append('Total pending '+v63_amount(total_due)+' | Advance '+v63_amount(total_adv))
    sections.extend([customers,balances])
    product_lines=[f'{name} {v63_quantity(qty)} {unit}  {v63_amount(amount)}'
                   for (name,unit),(qty,amount) in products.items()]
    sections.append(['3. PRODUCT SALES']+(product_lines or ['No products sold']))

    suppliers=['4. PURCHASES AND SUPPLIERS']
    for supplier,name,unit,qty,amount in rows('''SELECT p.supplier,pr.name,pr.unit,SUM(p.qty),SUM(p.amount)
       FROM purchases p JOIN products pr ON pr.id=p.product_id WHERE substr(p.created,1,10)=?
       GROUP BY p.supplier,pr.name,pr.unit ORDER BY p.supplier,pr.name,pr.unit''',(day,)):
        suppliers.append(f"{supplier or 'Unassigned'} | {name} {v63_quantity(qty)} {unit}  {v63_amount(amount)}")
    for supplier,paid,net in rows('''WITH ledger AS (
            SELECT supplier,substr(created,1,10) AS dt,amount,paid FROM purchases
            UNION ALL SELECT supplier,substr(created,1,10),0,amount FROM supplier_payments
        )
        SELECT supplier,SUM(CASE WHEN dt=? THEN paid ELSE 0 END),ROUND(SUM(amount-paid),2)
        FROM ledger WHERE dt<=? GROUP BY supplier ORDER BY supplier''',(day,day)):
        if paid or net:
            position='Advance' if net<0 else 'Due'
            suppliers.append(f"{supplier or 'Unassigned'} | Paid {v63_amount(paid)} | {position} {v63_amount(abs(net))}")
    if len(suppliers)==1:suppliers.append('No purchases or balances')
    sections.append(suppliers)

    stock=['5. STOCK BY PRODUCT']
    alerts=[]
    mismatch=con.execute('''SELECT COUNT(*) FROM invoices i
        LEFT JOIN (SELECT invoice_id,SUM(amount) AS paid FROM payments GROUP BY invoice_id) p ON i.id=p.invoice_id
        WHERE substr(i.created,1,10)<=? AND ABS(i.paid-COALESCE(p.paid,0))>0.005''',(day,)).fetchone()[0]
    if mismatch:alerts.append(f'Review payment history for {mismatch} bills with inconsistent totals')
    live=dict(rows('SELECT name,stock FROM products')) if day==closing_now().date().isoformat() else {}
    for name,unit,opening,stock_in,stock_out,closing in stock_register_rows(day):
        if closing < -0.0001:alerts.append('Negative stock for '+name)
        if name in live and abs(float(live[name])-float(closing))>0.001:
            alerts.append('Stock mismatch for '+name)
        if any(abs(float(x))>=0.0001 for x in (opening,stock_in,stock_out,closing)):
            stock.append(f'{name} ({unit}) | Open {v63_quantity(opening)} | IN {v63_quantity(stock_in)} | OUT {v63_quantity(stock_out)} | Close {v63_quantity(closing)}')
    if len(stock)==1:stock.append('No stock movement or balance recorded')
    sections.append(stock)
    sections.append(['6. BUSINESS ALERTS']+(alerts or ['No stock or payment alerts']))
    return sections,alerts

def report_fingerprint(sections):
    # Hash only stable report content, excluding the time it was prepared.
    # This catches backdated corrections, deletions and same-second changes.
    return hashlib.sha256(json.dumps(sections,ensure_ascii=False).encode('utf-8')).hexdigest()

def v63_split_sections(sections,limit=3500):
    full='\n\n'.join('\n'.join(s) for s in sections)
    if len(full)<=limit:return [full]
    day=sections[0][0].split(' | ')[-1]
    heading='DAILY REPORT '+day+' | Part '
    available=limit-len(heading)-16
    if available<1:raise ValueError('WhatsApp message limit too small')
    chunks=[]
    while len(full)>available:
        cut=full.rfind('\n',0,available+1)
        if cut<=0:cut=available
        chunks.append(full[:cut])
        full=full[cut:].lstrip('\n')
    if full:chunks.append(full)
    return [f'{heading}{index}/{len(chunks)}\n{part}' for index,part in enumerate(chunks,1)]

def v63_clipboard(message):
    root.clipboard_clear()
    root.clipboard_append(message)
    root.update_idletasks()

_closing_active=False
def v63_prepare_report():
    global _closing_active
    if _closing_active:return
    _closing_active=True
    try:
        day=selected_closing_day()
        before=con.execute('PRAGMA data_version').fetchone()
        backup_file=automatic_backup(force=True)
        if not backup_file.is_file() or backup_file.stat().st_size==0:
            raise RuntimeError('Missing closing backup. Please check storage space.')
        sections,alerts=v63_report(day)
        if before!=con.execute('PRAGMA data_version').fetchone():
            raise RuntimeError('Data changed in another window. Please prepare the report again.')
        fingerprint=report_fingerprint(sections)
        now=closing_now()
        sections[0].append('Prepared '+now.strftime('%d %b %Y %I:%M %p IST'))
        sections.append(['Backup verified'])
        report='\n\n'.join('\n'.join(section) for section in sections)
        file=CLOSING_DIR/f'ASCT_Daily_Closing_{day}_{now:%Y%m%d_%H%M%S_%f}.txt'
        file.write_text(report,encoding='utf-8-sig')
        parts=v63_split_sections(sections)
        # Keep private customer balances out of browser URLs and history.
        if not webbrowser.open('https://web.whatsapp.com/send?phone='+OWNER_WHATSAPP):
            raise RuntimeError(f'Unable to open WhatsApp. The report is saved at {file}')
        for index,part in enumerate(parts,1):
            v63_clipboard(part)
            note=(f'Part {index} of {len(parts)} copied for the owner (+{OWNER_WHATSAPP}).\n'
                  'Check the recipient, paste with Ctrl+V and press Send in WhatsApp.\n'
                  'Click OK after sending. Cancel to leave the report unconfirmed.')
            if index==1:
                note+=f'\n\nBackup saved at {backup_file}\nReport saved at {file}'
                if alerts:note+='\n\n'+'\n'.join(alerts[:5])
            if not messagebox.askokcancel('Daily closing • '+day,note,default='cancel'):return
        if messagebox.askyesno('Confirm WhatsApp send',
            'Did you send the entire report to the owner?\nThis records your confirmation only. WhatsApp delivery cannot be verified.',default='no'):
            status=CLOSING_DIR/f'ASCT_Confirmed_Sent_{day}.txt'
            tmp=status.with_suffix('.tmp')
            tmp.write_text('User-confirmed WhatsApp send (delivery unverified) '+closing_now().isoformat(timespec='seconds')+
                f'\nParts: {len(parts)}\nReport: {file}\nFingerprint: {fingerprint}',encoding='utf-8')
            tmp.replace(status)
            if v64_report_state(day)!='confirmed':
                messagebox.showwarning('Review daily report','Business records changed during preparation. Please prepare an updated report.')
    except Exception as ex:
        messagebox.showerror('Daily closing failed','No new send confirmation recorded.\n'+str(ex))
    finally:
        _closing_active=False

ttk.Button(closing_frame,text='Prepare owner WhatsApp report',command=v63_prepare_report).pack(side='left',padx=9)

def v64_report_state(day):
    sent=CLOSING_DIR/f'ASCT_Confirmed_Sent_{day}.txt'
    try:
        content=sent.read_text(encoding='utf-8')
        match=re.search(r'\nFingerprint: ([a-f0-9]{64})\Z',content)
        if not match:return 'review'  # Legacy records lack a verifiable snapshot.
        sections,_=v63_report(day)
        return 'confirmed' if report_fingerprint(sections)==match.group(1) else 'revised'
    except FileNotFoundError:return 'unsent'
    except (OSError,TypeError,ValueError,sqlite3.Error):return 'review'

def v61_shutdown():
    global _closing_active
    if _closing_active:return
    if stock_mode:
        if (v74_cart or purchase_qty.get().strip() or purchase_cost.get().strip() or purchase_paid.get().strip()) and not messagebox.askyesno(
                'Unsaved purchase','Close without saving this purchase?',parent=root,default='no'):return
        if ROLE=='stock':
            root.destroy()
            return
    if (customer_page.dirty() or bulk_dirty()) and not messagebox.askyesno(
            'Unsaved customer','Discard unsaved customer changes?',default='no'):return
    if cart:
        prompt=('Save changes to the held bill before closing?' if active_hold is not None
                else 'Save the current bill as a draft before closing?')
        choice=messagebox.askyesnocancel('Unsaved bill',prompt)
        if choice is None:return
        if choice and not save_bill_draft():return
    day=closing_now().date().isoformat()
    state=v64_report_state(day)
    if state!='confirmed':
        reason={'unsent':'Today’s owner WhatsApp report has no send confirmation.',
                'revised':'Business records have changed. The owner report needs updating.',
                'review':'Unable to verify today’s report status. Please review.'}[state]
        _closing_active=True
        try:
            choice=messagebox.askyesnocancel('Daily closing reminder',reason+
                '\n\nYES   Prepare backup and report now\nNO    Exit without sending\nCANCEL   Keep the app open')
        finally:
            _closing_active=False
        if choice is None:return
        if choice:
            closing_date.set(day)
            v63_prepare_report()
            if v64_report_state(day)!='confirmed':return
    root.destroy()
root.protocol('WM_DELETE_WINDOW',v61_shutdown)

_v81_last_closing_reminder_day=None
def v61_reminder():
    global _v81_last_closing_reminder_day
    now=closing_now()
    day=now.date().isoformat()
    if not _closing_active and (now.hour,now.minute)>=(23,30) and _v81_last_closing_reminder_day!=day:
        if v64_report_state(day)!='confirmed':
            _v81_last_closing_reminder_day=day
            messagebox.showwarning('11:30 PM IST closing reminder',
                'Today’s owner report is still pending.\nOpen Reports & Backup to prepare it.')
    root.after(60000,v61_reminder)
if ROLE!='stock':root.after(1000,v61_reminder)

# Save only the current form, never a draft on another page.
def save_shortcut(event):
    page=nb.tab(nb.select(),'text')
    if stock_mode and page=='Purchases':save_purchase_form()
    elif page=='New Bill':create_invoice()
    elif page=='Customers':save_customer_form()
root.bind('<Control-s>',save_shortcut)

# V81 Rev-1: Owner PIN + verified pre-reset backup + explicit confirmation.
# WhatsApp Cloud API is not required for local business reset.
V81_SECURITY_DIR=DATA/'Owner_Security'
V81_SECURITY_DIR.mkdir(parents=True,exist_ok=True)
V81_PIN_FILE=V81_SECURITY_DIR/'owner_pin.json'
V81_RESET_BACKUPS=DATA/'Pre_Reset_Backups'
V81_RESET_BACKUPS.mkdir(parents=True,exist_ok=True)

def v81_pin_hash(pin,salt):
    return hashlib.pbkdf2_hmac('sha256',pin.encode('utf-8'),bytes.fromhex(salt),300000).hex()

def v81_setup_pin():
    if V81_PIN_FILE.exists():
        return messagebox.showinfo('Owner PIN','Owner PIN is already configured. Contact the owner to change it.')
    a=simpledialog.askstring('Owner PIN setup','Create a 6-12 digit owner PIN:',show='*',parent=root)
    if a is None:return
    if not a.isdigit() or not 6<=len(a)<=12:
        return messagebox.showerror('Invalid PIN','Use 6-12 digits.')
    b=simpledialog.askstring('Confirm PIN','Enter the same PIN again:',show='*',parent=root)
    if a!=b:return messagebox.showerror('PIN mismatch','PIN was not saved.')
    salt=secrets.token_hex(16)
    try:
        # Exclusive creation prevents two setup dialogs replacing each other's PIN.
        payload=json.dumps({'salt':salt,'hash':v81_pin_hash(a,salt)})
        with V81_PIN_FILE.open('x',encoding='utf-8') as handle:
            handle.write(payload)
    except OSError as exc:
        return messagebox.showerror('PIN setup failed',str(exc))
    messagebox.showinfo('Owner PIN','PIN configured. Keep it private and secure.')

def v81_verify_pin(pin):
    try:
        stored=json.loads(V81_PIN_FILE.read_text(encoding='utf-8'))
        return secrets.compare_digest(v81_pin_hash(pin,stored['salt']),stored['hash'])
    except (OSError,TypeError,ValueError,KeyError):return False

def v81_authorize_reset():
    import time
    lockfile=V81_SECURITY_DIR/'pin_attempts.json'
    try:
        state=json.loads(lockfile.read_text(encoding='utf-8'))
        if (not isinstance(state,dict) or not isinstance(state.get('count'),int)
                or not 0<=state['count']<5 or not isinstance(state.get('until'),(int,float))
                or not 0<=state['until']<float('inf')):
            raise ValueError('Unable to verify owner PIN lock status.')
    except FileNotFoundError:
        state={'count':0,'until':0}
    if time.time()<state['until']:
        messagebox.showerror('Locked','Too many incorrect PINs. Try again after 15 minutes.')
        return False
    pin=simpledialog.askstring('Owner authorization','Enter your owner PIN',show='*',parent=root)
    if pin is None:return False
    valid=v81_verify_pin(pin)
    if valid:
        state={'count':0,'until':0}
    else:
        state['count']+=1
        if state['count']>=5:state={'count':0,'until':time.time()+900}
    tmp=lockfile.with_suffix('.tmp')
    tmp.write_text(json.dumps(state),encoding='utf-8')
    tmp.replace(lockfile)
    if not valid:
        reason='Too many attempts. Try again in 15 minutes.' if state['until'] else 'Incorrect owner PIN.'
        messagebox.showerror('Invalid PIN',reason+' No business data was changed.')
    return valid

def v81_reset_business_data():
    # Another live stock window could otherwise refer to product IDs from before the reset.
    if ROLE=='all':return _reset_business_data()  # Both editor locks are held.
    other=LocalLock(DATA,'stock')
    if not other.acquire():
        return messagebox.showwarning('Reset stopped','Close Purchase & Stock before resetting the business.')
    try:return _reset_business_data()
    finally:other.release()

def _reset_business_data():
    if not V81_PIN_FILE.exists():
        return messagebox.showerror('Owner PIN required','Set the owner PIN first.')
    if not messagebox.askyesno('Complete business reset',
        'This clears customers, suppliers, invoices, expenses, purchases, payments, stock history and the recycle bin.\n\n'
        'Shop settings and your owner PIN stay in place. Bill numbers continue in sequence to avoid reusing an old receipt. '
        'A backup and any saved bill draft will be archived. '
        'Unsaved work will be lost and the app will close. Continue?',parent=root,default='no'):return
    try:
        if not v81_authorize_reset():return
        confirm=simpledialog.askstring('Final confirmation',
            'Type RESET ALL BUSINESS DATA to permanently clear records',parent=root)
        if confirm!='RESET ALL BUSINESS DATA':return
        if con.in_transaction:
            raise RuntimeError('A transaction is still open. Finish it before resetting.')
        version=con.execute('PRAGMA data_version').fetchone()
        backup=verified_backup(V81_RESET_BACKUPS/f'ASCT_PRE_RESET_{datetime.now():%Y%m%d_%H%M%S_%f}.db')
        archived_draft=backup.with_suffix('.draft.json')
        try:
            with con:
                con.execute('BEGIN IMMEDIATE')
                if version!=con.execute('PRAGMA data_version').fetchone():
                    raise RuntimeError('Data changed during backup. Close other billing windows and try again.')
                # Keep FK enforcement on. Validate the reseeded database before commit.
                con.execute('PRAGMA defer_foreign_keys=ON')
                tables=rows("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
                for (name,) in tables:
                    # Existing PDFs are stored separately under the invoice number.
                    if name in ('business_settings','invoice_sequence'):continue
                    if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*',name):raise RuntimeError('Unexpected table name')
                    con.execute('DELETE FROM "'+name+'"')
                con.executemany("INSERT INTO products(name,unit) VALUES(?,?)",PRODUCT_CATALOG+[('Packing Bag','Nos')])
                con.execute("INSERT INTO stock_register_baseline(product_id,initial_qty,started) SELECT id,0,datetime('now','localtime') FROM products")
                if con.execute('PRAGMA foreign_key_check').fetchone():
                    raise RuntimeError('Foreign key check failed. Reset rolled back.')
                if DRAFT_FILE.exists():DRAFT_FILE.rename(archived_draft)
        except Exception:
            if archived_draft.exists() and not DRAFT_FILE.exists():
                archived_draft.rename(DRAFT_FILE)
            raise
    except Exception as ex:
        return messagebox.showerror('Reset stopped','Reset did not complete.\n'+str(ex))
    # Discard every open editor and in-memory cart before IDs can be reused.
    messagebox.showinfo('Reset completed','Reopen the app to start using the new accounts.\n\nVerified backup saved at\n'+str(backup))
    root.destroy()

v81_security=ttk.LabelFrame(tabs['Shop Settings'],text='Owner security and data reset',padding=12)
v81_security.pack(fill='x',padx=15,pady=10)
ttk.Label(v81_security,text='Reset clears business records. Your shop details are retained. A verified backup, owner PIN and typed confirmation are required.',wraplength=780).pack(anchor='w')
ttk.Button(v81_security,text='Set up owner PIN',command=v81_setup_pin).pack(side='left',padx=5,pady=8)
ttk.Button(v81_security,text='Complete business reset',style='Danger.TButton',command=v81_reset_business_data).pack(side='left',padx=5,pady=8)

if ROLE!='stock':
    purge_expired_recycle()
    refresh_recycle()

# Keep both editors on the same catalogue order and identify products by database ID.
product_order = "CASE name " + " ".join(f"WHEN '{name}' THEN {i}" for i,(name,unit) in enumerate(STOCK_CATALOG,1)) + " ELSE 99 END, name"
catalog_query=f"SELECT id,name FROM products WHERE active=1 ORDER BY {product_order}"

def refresh_all():
    if ROLE!='sales':
        refresh_products()
        refresh_stock_history()
        refresh_purchases()
        refresh_supplier_accounts()
        v66_refresh_management()
        refresh_bag_management()
        if valid_stock_date():refresh_daily_stock_register()
        refresh_combo(purchase_product,catalog_query)
        refresh_combo(daily_product,catalog_query)
    if ROLE=='stock':return
    if ROLE=='full':
        refresh_profit_loss()
        refresh_dashboard()
    elif ROLE=='all':
        if page_title.get()=='Dashboard':home.refresh()
        elif page_title.get()=='Account overview':refresh_dashboard()
        elif page_title.get()=='Profit & Loss':refresh_profit_loss()
    refresh_customers()
    refresh_opening_table()
    refresh_history()
    refresh_reports()
    refresh_sales_customers()
    refresh_sales_report()
    refresh_account_payment_history()
    refresh_combo(cp_customer,'SELECT id,name FROM customers ORDER BY name',blank=True)
    # An edit to a customer's name must not detach the active sale from their account.
    selected_id=combo_id(bill_customer.get())
    filter_bill_customers()
    if selected_id:
        selected=con.execute('SELECT name FROM customers WHERE id=?',(selected_id,)).fetchone()
        if selected:
            label=f'{selected_id} | {selected[0]}'
            if label not in bill_customer['values']:customer_search.set('')
            bill_customer.set(label)
        else:
            bill_customer.set('')
        refresh_account_preview()
    refresh_combo(bill_product,catalog_query)
    current=con.execute('SELECT id,rate,unit FROM products WHERE id=?',(combo_id(bill_product.get()),)).fetchone()
    if current!=_rate_snapshot:selected_product()
    else:stock_preview()

def sync_sales_stock():
    """Keep the user’s in-progress sale intact when the other app commits."""
    global _rate_snapshot
    pid=combo_id(bill_product.get())
    choices={key:f'{key} | {name}' for key,name in rows(catalog_query)}
    bill_product.configure(values=list(choices.values()))
    if pid is not None and pid not in choices:
        bill_product.set('')
        _rate_snapshot=None
    elif pid is not None:
        if bill_product.get()!=choices[pid]:bill_product.set(choices[pid])
        product=con.execute('SELECT id,rate,unit FROM products WHERE id=?',(pid,)).fetchone()
        if product and _rate_snapshot and pid==_rate_snapshot[0] and product!=_rate_snapshot:
            if bill_rate.get()==str(_rate_snapshot[1]):
                bill_rate.delete(0,'end')
                bill_rate.insert(0,str(product[1]))
            _rate_snapshot=product
            locale.update(bill_rate_label,f'Rate / {product[2]}')
    stock_preview()

def sync_stock_quantities():
    global loaded_stock
    # Sales only affects quantity. Avoid rebuilding selected rows or discarding an edit.
    levels=dict(rows('SELECT id,stock FROM products'))
    for row in product_tree.get_children():
        pid=product_display_id_map.get(int(product_tree.set(row,'S.No')))
        if pid in levels:product_tree.set(row,'Stock',round(levels[pid],4))
    pid=selected_stock_product_id()
    if loaded_stock and pid==loaded_stock[0] and pid in levels and levels[pid]!=loaded_stock[1]:
        if p_stock.get()==str(loaded_stock[1]):
            p_stock.delete(0,'end')
            p_stock.insert(0,str(levels[pid]))
            loaded_stock=(pid,levels[pid])
    if valid_stock_date():refresh_daily_stock_register()
    if page_title.get()=='Packing Bags':refresh_bag_management()

def sync_linked_apps():
    global linked_version
    if con.in_transaction:return
    version=con.execute('PRAGMA data_version').fetchone()[0]
    if version==linked_version:return
    if ROLE=='sales':sync_sales_stock()
    elif ROLE=='stock':sync_stock_quantities()
    linked_version=version

def watch_link():
    try:sync_linked_apps()
    except sqlite3.Error:pass  # Retry the same version after a transient writer lock.
    finally:root.after(1300,watch_link)

linked_version=con.execute('PRAGMA data_version').fetchone()[0]
ui.scale_tables([page for key,page in tabs.items() if key in nav.buttons and key not in ('Dashboard','Account overview','New Bill','Purchases','Profit & Loss')])
refresh_all()
if ROLE!='stock':selected_product()
nb.bind('<<NotebookTabChanged>>',highlight_active_tab)
root.bind('<F2>',lambda event:navigate('Purchases' if ROLE=='stock' else 'New Bill'))
highlight_active_tab()
refresh_clock()
ui.listen(locale.apply)
startup_lock.release()
if ROLE in ('sales','stock'):root.after(1300,watch_link)
if ROLE=='all':root.bind('<F3>',lambda event:navigate('Purchases'))
if ROLE!='stock':
    _show_hold_count()
    ui.listen(fit_bill_actions)
    def billing_shortcut(event):
        if nb.select()==str(tab_pages['New Bill']) and not root.grab_current():
            {'F4':preview_current_bill,'F6':hold_current_bill,'F7':open_held_bills}[event.keysym]()
            return 'break'
    for key in ('<F4>','<F6>','<F7>'):root.bind(key,billing_shortcut)
if __name__ == '__main__':
    try:
        if os.name=='nt':root.state('zoomed')
        root.mainloop()
    finally:
        if ROLE=='all':home.close()
        con.close()
        role_lock.release()
