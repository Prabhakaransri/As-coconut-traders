# AS Coconut Traders · V82.6 for Windows x64

One setup offers two ways to work. Try All-in-One or open the separate editors. Both use the same local SQLite database in your usual Windows account. Each saved transaction is shared. Enter it only once.

| Shortcut | Work |
| --- | --- |
| **ASCT All-in-One** (orange) | Use a single window for billing, purchasing, stock, customer and supplier accounts, profit and reports. |
| **ASCT Sales** (blue) | Create and print bills, collect customer payments, review sales, save expenses, back up and change shop settings. |
| **ASCT Purchase & Stock** (green) | Enter supplier purchases and payments, maintain prices and inventory, and check daily stock and packing bags. |
| **ASCT Owner Dashboard** (purple) | Review sales, purchases, current stock, net profit and itemised sales without editing business data. |

## Try both layouts

Open **ASCT All-in-One**. The dashboard shows sales, purchases, current stock and net profit, with a calendar for past sales. Double-click a bill to see the items. Use **F2** for a new bill, **F3** for purchases and **Ctrl+S** to save the active form. Expand the three sidebar sections for history, ledgers, packing bags, reports and shop settings. **Profit & loss** displays the cost and margin for each product and subtracts expenses once from overall profit.

To switch, save your work and close All-in-One. You can now open Sales and Purchase & Stock together. Close both editors to return to All-in-One. The read-only Owner Dashboard works with either layout. No second installation or data import is required. The separate launchers organise your work. Anyone using this Windows account can open the editors.

## Upgrade safely

1. Close all previous versions. Copy the entire `%LOCALAPPDATA%\AS_Coconut_Traders_V72_Fresh_Start` folder to a safe location. This includes the database, local receipts, settings and owner files.
2. Extract the Setup ZIP and run `AS_Coconut_Traders_Setup_V82.6.exe` once. Keep desktop shortcuts selected. For a portable installation, extract the entire portable ZIP together. Keep `ASCT_AllInOne.exe`, `ASCT_Sales.exe`, `ASCT_Stock.exe`, `ASCT_Owner.exe` and `_internal` together. Use your usual Windows account.
3. V82.6 uses the same database as V82.5. When moving from a version without held bills, the app makes a verified SQLite backup in `Backups` before adding the table. If this backup fails the upgrade stops. Daily snapshots go in `Automatic_Backups`. The **Back up** button saves a separate verified database file.
4. Verify shop identity, recent bills, customer balances and quantities. If a familiar account appears blank, close the app and check your Windows profile and original folder before entering any transactions. Never use **Complete business reset** to upgrade.
5. Check one existing bill in **Bill history → View bill → Print preview**. Match the printer tray to the selected A6 or A5 size. Physical printing depends on the installed printer and PDF viewer. WhatsApp messages and attachments need manual review and sending.

To roll back, close all the apps and any older version and retain a separate copy of the whole V82 data folder. Restore the full pre-upgrade folder alongside your old application only after accounting for any transactions added since the backup. A database snapshot alone does not include external receipts or owner PIN files.

## Customer balances and bags

- Open **Customers**, or use **+** beside Customer on New Bill. Enter the old unpaid amount in **Old pending** or the unused deposit in **Unused advance**. Leave both blank for a settled account. **Save Customer** stores the details together. **Save & bill** also selects that customer on New Bill. Use **New customer** to leave edit mode.
- The table shows the current due or advance. Selecting a customer loads the original opening amount for correction. A correction requires confirmation and a verified backup. **Bulk balances** lets you update multiple opening amounts. Opening amounts are carried forward separately from sales and payments. Do not enter a balance again if its original bills are already in this app. Enter subsequent payments in **Customer Ledger**.
- In Purchase & Stock or All-in-One, choose **Packing Bag** on Purchases or **Buy bags** for a separate bag purchase. If you already have bags on hand, use **Bag stock & price** to set the actual stock and selling rate. Record a purchase only once. On **New Bill** use **Add bags** or choose **Packing Bag** from Product. Use whole bags. The remaining count includes items in the cart. Saving the bill posts the stock change.

## Language and print

In All-in-One or Sales, use **தமிழ் / EN** in the header, the label beside **Bill total**, or **Shop settings → Language & print**. Choose the app language and bill language independently. Choose portrait **A6** (105 × 148 mm) or **A5** (148 × 210 mm), then click **சேமி / Save**. The initial settings are English in both places and A6. Preferences stay in the current Windows account. Changing the language leaves the current cart open. In Purchase & Stock and Owner Dashboard the language button switches the local interface between English and Tamil without changing the print settings.

Bill PDFs, previews, direct printing, WhatsApp bill images and customer statement PDFs use the output settings. Fixed-size sheets continue on additional pages when necessary. Choose **Black & white** or **Colour** above the save buttons, in **Language & print** or in the F4 preview. The choice is remembered for future bills, reprints and print previews. The initial mode is black and white. Permanent bill PDFs and WhatsApp images remain in colour. Direct printing requests the paper and colour mode for this job only. If the printer cannot confirm the settings before printing, the app opens a matching print PDF for manual printing. Colour output requires a colour printer. Check paper and use Actual size. Check the print queue before retrying a failed job.

The four bill variants have separate filenames, for example `_A5_TA.pdf`. Older PDFs are retained. Use **Recreate PDF** to refresh a previously saved copy after changing shop settings. Customer and shop details stay as entered. The bundled Noto Sans Tamil fonts use the SIL Open Font License in `fonts/OFL.txt`.

## Display settings

V82.6 renders text, table rows, buttons and dashboard values at the monitor's native pixel density. Use the **−** and **+** buttons in the header or **Ctrl+−** and **Ctrl++** to adjust the size from 90% to 140%. Click the percentage or press **Ctrl+0** to return to 100%. These changes keep your current bill open. The app remembers the last size on this Windows account.

The menu collapses to icons on smaller displays. Hover over an icon to see the page name or click the menu button next to the page title to expand it. Scroll to reach the lower panels.

## Billing for an earlier day

In All-in-One or Sales, under **New Bill → Bill date**, select **Yesterday** or choose the day from the calendar. You can also type `YYYY-MM-DD`. Check the highlighted date before saving. Pick **Today** to return to the current date.

- The date applies to a new invoice, its payment and any extra advance entered on that bill. Later payments taken separately use their own dates. The invoice number uses the chosen day and the next unique sequence number. The time comes from the PC clock.
- The date appears in the PDF, daily sales, customer ledger, daily closing and stock register. The stock audit records when the quantity actually changed. Stock is checked against current availability. Check the opening balance and receipts for a past day if a late entry makes its closing stock negative.
- Drafts keep their date. Saving or clearing a bill resets the next bill to today. Invalid dates, future dates and dates before the last bulk reset for a billed product are blocked.
- Previously issued bills and saved PDF copies retain their original details. Review the daily closing for the affected day and prepare a revised report if one was sent.

## Purchases and owner view

Choose the supplier and enter the product, quantity and cost. **Add item** stages another line. **Save purchase** or **Ctrl+S** also includes the last filled line. Review the displayed total and confirm once. Sales and Purchase & Stock refresh each other's stock within a few seconds. If a quantity changed while you were entering a stock correction, reselect the item before saving.

In Owner Dashboard, use the date controls and double-click a sale to see the products, quantities, rates and totals. On a narrow screen switch between sales and stock. Inventory quantities and value always reflect **current stock** at the current recorded unit cost. The other totals use the chosen period. Sales include GST. Net profit uses sales before GST minus the cost of the items sold and recorded expenses. The app records the product cost at the time a new bill is saved, including late entries. Bills without a saved cost use the current cost as an estimate. Missing or zero costs can overstate profit.

## Switching between customers

- In Sales or All-in-One, use **F4** in New Bill to review the selected Tamil or English bill on A6 or A5. Switch between colour and black and white, zoom or change pages. Esc returns to editing. A preview does not save or print a bill.
- **Hold (F6)** keeps the current bill and opens a fresh cart. **Held (F7)** lists unfinished bills, including those from previous sessions. Double-click a row to resume. If another bill is open you can hold it first. Holding the same bill again updates it. Clearing the cart leaves its held copy available. Use Delete in Held to discard a saved copy.
- The original bill date, items, customer and payment fields are retained. Holding a bill makes no payment or sale entry, consumes no invoice number and reserves no stock. Check rates, stock and payment again when resuming. Posting a held bill removes it from Held in the same transaction.
- Use **Ctrl+F** for Bill history. Find a customer, phone number or bill number. Select a date and Paid or Unpaid to see totals for the matching bills. These filters leave the payment selector unchanged. For account credits, check Customer Ledger.

## Daily work

- Press F2 for a new bill. Search for a customer by name or phone, then press Enter. Choose Walk-in for exact payment. Enter quantity and rate. Press Enter on the rate to add a line. Double-click a quantity or rate to edit it.
- **Pay this bill** deducts the customer's available advance from the current bill. **Ctrl+S** saves and opens the PDF. **Save + print** sends one print request. If the viewer fails after saving, use History to reopen the invoice.
- **Bill balance** reflects payments recorded against one invoice. **Customer Ledger** includes opening balances and separate customer payments. The payment selector applies available account credits against the oldest outstanding bills first, without changing historical invoice amounts.
- The new stock register links purchases and sales to their movements. Edits or reversals correct those movements while retaining the audit log. V81 Rev-1 packing-bag links are imported where they match. Older unlinked movements remain visible to avoid guessing which transaction they belonged to.
- The daily closing report uses dated receipts, including later payments. Set the PC clock to India time for local transaction dates. The 11.30 pm IST reminder requires the app to be open. Report confirmation is the operator's record and cannot establish WhatsApp delivery.
- A complete reset requires a PIN, a typed confirmation and a verified backup. It closes the app and preserves shop settings and the invoice number sequence. Old V80 and V81 notes describe those releases only.

## Development and checks

Install Python 3.13 with Tk, then run `python -m pip install -r requirements-build.txt`, `python -m unittest discover -s tests -v` and `python RUN_AUTOMATED_TESTS.py`. For a headless Linux run install Xvfb, xauth and DejaVu Sans. The test runner isolates each suite under a new temporary LOCALAPPDATA directory. It does not print or send messages.

For source use, launch `python AS_Coconut_Traders_Billing.py --all` for All-in-One. The separate apps use `python AS_Coconut_Traders_Billing.py`, `python AS_Coconut_Traders_Billing.py --stock` or `python asct_owner.py`. Use a disposable LOCALAPPDATA directory for testing.

Run `BUILD_WINDOWS11.bat` for a local build. The Windows workflow checks the packaged artwork, launches the separate apps and switches to All-in-One, compiles the installer, then checks the installed EXEs in a separate temporary directory. Keep databases, customer data, backup files and real receipts out of Git.
