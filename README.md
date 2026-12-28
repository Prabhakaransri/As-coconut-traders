# AS Coconut Traders · Premium Billing V82.2

Windows desktop billing, customer accounts, supplier purchases and stock. This update builds on V81 Rev-1 (`d31c0f7`). The original logo, existing data directory and all 14 screens are retained.

## Upgrade safely

1. Close all previous versions. Copy the entire `%LOCALAPPDATA%\AS_Coconut_Traders_V72_Fresh_Start` folder to a safe location. This includes the database, local receipts, settings and owner files.
2. Use the Windows x64 installer, or extract the entire portable folder and run `AS_Coconut_Traders_Billing.exe`. Keep the adjacent `_internal` folder. Use your usual Windows account.
3. Before the first V82 schema change the app takes a verified SQLite backup in `Backups`. If this backup fails the upgrade stops. Daily snapshots go in `Automatic_Backups`. The **Back up** button saves a separate verified database file.
4. Verify shop identity, recent bills, customer balances and quantities. If a familiar account appears blank, close the app and check your Windows profile and original folder before entering any transactions. Never use **Complete business reset** to upgrade.
5. Check one existing bill in **Bill history → View bill → Print preview**. Match the printer tray to the selected A6 or A5 size. Physical printing depends on the installed printer and PDF viewer. WhatsApp messages and attachments need manual review and sending.

To roll back, close both versions and retain a separate copy of the whole V82 data folder. Restore the full pre-upgrade folder alongside your old application only after accounting for any transactions added since the backup. A database snapshot alone does not include external receipts or owner PIN files.

## Language and print

Use **தமிழ் / EN** in the header, the label beside **Bill total**, or **Shop settings → Language & print**. Choose the app language and bill language independently. Choose portrait **A6** (105 × 148 mm) or **A5** (148 × 210 mm), then click **சேமி / Save**. The initial settings are English in both places and A6. Preferences stay in the current Windows account. Changing the language leaves the current cart open.

Bill PDFs, previews, direct printing, WhatsApp bill images and customer statement PDFs use the output settings. Fixed-size sheets continue on additional pages when necessary. Print preview uses the monochrome print layout. The app asks the default Windows printer for the selected paper on that job. If the driver cannot confirm the size before printing, the app opens the PDF for manual printing instead. Check paper and use Actual size. Check the print queue before retrying a failed job.

The four bill variants have separate filenames, for example `_A5_TA.pdf`. Older PDFs are retained. Use **Recreate PDF** to refresh a previously saved copy after changing shop settings. Customer and shop details stay as entered. The bundled Noto Sans Tamil fonts use the SIL Open Font License in `fonts/OFL.txt`.

## Display settings

V82.2 renders text, table rows, buttons and dashboard values at the monitor's native pixel density. Use the **−** and **+** buttons in the header or **Ctrl+−** and **Ctrl++** to adjust the size from 90% to 140%. Click the percentage or press **Ctrl+0** to return to 100%. These changes keep your current bill open. The app remembers the last size on this Windows account.

The menu collapses to icons on smaller displays. Hover over an icon to see the page name or click the menu button next to the page title to expand it. Scroll to reach the lower panels. On the dashboard, choose Sales or Collections and point at a day for the exact amount.

## Daily work

- Press F2 for a new bill. Search for a customer by name or phone, then press Enter. Choose Walk-in for exact payment. Enter quantity and rate. Press Enter on the rate to add a line. Double-click a quantity or rate to edit it.
- **Pay this bill** deducts the customer's available advance from the current bill. **Ctrl+S** saves and opens the PDF. **Save + print** sends one print request. If the viewer fails after saving, use History to reopen the invoice.
- **Bill balance** reflects payments recorded against one invoice. **Customer Ledger** includes opening balances and separate customer payments. The payment selector applies available account credits against the oldest outstanding bills first, without changing historical invoice amounts.
- The new stock register links purchases and sales to their movements. Edits or reversals correct those movements while retaining the audit log. V81 Rev-1 packing-bag links are imported where they match. Older unlinked movements remain visible to avoid guessing which transaction they belonged to.
- The daily closing report uses dated receipts, including later payments. Set the PC clock to India time for local transaction dates. The 11.30 pm IST reminder requires the app to be open. Report confirmation is the operator's record and cannot establish WhatsApp delivery.
- A complete reset requires a PIN, a typed confirmation and a verified backup. It closes the app and preserves shop settings and the invoice number sequence. Old V80 and V81 notes describe those releases only.

## Development and checks

Install Python 3.13 with Tk, then run `python -m pip install -r requirements-build.txt`, `python -m unittest discover -s tests -v` and `python RUN_AUTOMATED_TESTS.py`. For a headless Linux run install Xvfb, xauth and DejaVu Sans. The test runner isolates each suite under a new temporary LOCALAPPDATA directory. It does not print or send messages.

Run `BUILD_WINDOWS11.bat` for a local build. The V82.2 Windows workflow also checks packaged artwork and launches the EXE with a fresh database before compiling the installer. Keep databases, customer data, backup files and real receipts out of Git.
