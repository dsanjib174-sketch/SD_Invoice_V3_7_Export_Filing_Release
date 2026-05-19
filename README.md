# SD Invoice V3.7 Export & Filing Release

Added:
- GST/GSP export buttons
- Print GSTR-1
- Export GSTR-1 CSV
- Export GSTR-1 JSON
- Export HSN Summary CSV
- Export GST Summary CSV
- Tally/SAP export buttons
- Export Tally CSV
- Export Tally XML
- Export SAP CSV
- Export Accounting JSON

Rule:
Only final Tax Invoice records are included in GST, Ledger, Tally and SAP exports. Quotation, Proforma and Delivery Challan are excluded until converted to Tax Invoice.

Build Command:
pip install -r requirements.txt

Start Command:
gunicorn app:app
