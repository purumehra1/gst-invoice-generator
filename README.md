# 🧾 GST Invoice Generator

A complete, self-contained **Streamlit** app for creating GST-compliant tax
invoices for India. No sign-up, no API keys, no database — everything runs
locally in your browser session.

## Features

### 📝 Create Invoice
- Your business details in the sidebar (name, GSTIN, state, address).
- Customer / "Bill To" details with state selection.
- **Automatic CGST + SGST vs IGST logic** — the app detects intra-state vs
  inter-state supply from the two states and splits tax correctly.
- Editable line-item table (add/remove rows) with description, HSN/SAC, qty,
  rate, per-line discount %, and GST rate.
- Live totals: taxable value, tax breakup, round-off, total payable.
- **Amount in words** in Indian numbering (lakh/crore) generated automatically.
- Save invoices to the in-session dashboard.

### 👁 Preview & Export
- Pixel-clean printable HTML invoice preview.
- **HSN-wise GST summary** (GSTR-style).
- Download as **HTML** (open then print, Save as PDF), **CSV** line items, or
  structured **JSON**.

### 🧮 GST Calculator
- Add or remove GST from any amount (inclusive / exclusive modes).
- CGST / SGST / IGST split.
- Built-in GST rate reference table.

### 📊 Dashboard
- Register of all saved invoices with totals (billed, GST, taxable).
- Charts: billing by customer, supply-type split, GST by destination state.
- Export the full register as CSV.

## Run locally

    pip install -r requirements.txt
    streamlit run app.py

Then open the URL Streamlit prints (usually http://localhost:8501).

## Notes
- All GST state codes for Indian states/UTs are built in.
- Calculations are provided for convenience. Always verify rates and rules
  against current GST regulations before filing returns.
- Saved invoices live in the Streamlit session only (cleared on restart),
  which keeps the app dependency-free. Export to CSV/JSON to persist them.
