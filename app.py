"""
GST Invoice Generator
=====================
A complete Streamlit app to create GST-compliant invoices (India), preview &
download them, run quick GST calculations, and view simple analytics.

No API keys, no external services. Pure Python + Streamlit + pandas.
"""

from __future__ import annotations

import io
import json
from datetime import date, datetime

import pandas as pd
import streamlit as st

# --------------------------------------------------------------------------- #
# Reference data
# --------------------------------------------------------------------------- #

# Indian states / UTs with their official GST state codes.
STATE_CODES = {
    "Jammu and Kashmir": "01", "Himachal Pradesh": "02", "Punjab": "03",
    "Chandigarh": "04", "Uttarakhand": "05", "Haryana": "06", "Delhi": "07",
    "Rajasthan": "08", "Uttar Pradesh": "09", "Bihar": "10", "Sikkim": "11",
    "Arunachal Pradesh": "12", "Nagaland": "13", "Manipur": "14",
    "Mizoram": "15", "Tripura": "16", "Meghalaya": "17", "Assam": "18",
    "West Bengal": "19", "Jharkhand": "20", "Odisha": "21",
    "Chhattisgarh": "22", "Madhya Pradesh": "23", "Gujarat": "24",
    "Daman and Diu": "25", "Dadra and Nagar Haveli": "26", "Maharashtra": "27",
    "Karnataka": "29", "Goa": "30", "Lakshadweep": "31", "Kerala": "32",
    "Tamil Nadu": "33", "Puducherry": "34", "Andaman and Nicobar Islands": "35",
    "Telangana": "36", "Andhra Pradesh": "37", "Ladakh": "38",
}

GST_RATES = [0.0, 0.25, 3.0, 5.0, 12.0, 18.0, 28.0]

CURRENCY = "₹"

# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def money(x: float) -> str:
    """Format a number as Indian-style currency string."""
    return f"{CURRENCY}{x:,.2f}"


def num_to_words_inr(amount: float) -> str:
    """Convert a rupee amount to words (Indian numbering: lakh/crore)."""
    amount = round(amount, 2)
    rupees = int(amount)
    paise = int(round((amount - rupees) * 100))

    ones = [
        "Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven",
        "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen",
        "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen",
    ]
    tens = [
        "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy",
        "Eighty", "Ninety",
    ]

    def two(n: int) -> str:
        if n < 20:
            return ones[n]
        return (tens[n // 10] + (" " + ones[n % 10] if n % 10 else "")).strip()

    def three(n: int) -> str:
        if n >= 100:
            return (ones[n // 100] + " Hundred"
                    + (" " + two(n % 100) if n % 100 else "")).strip()
        return two(n)

    if rupees == 0:
        words = "Zero"
    else:
        crore = rupees // 10_000_000
        rupees %= 10_000_000
        lakh = rupees // 100_000
        rupees %= 100_000
        thousand = rupees // 1_000
        rupees %= 1_000
        hundred = rupees

        parts = []
        if crore:
            parts.append(three(crore) + " Crore")
        if lakh:
            parts.append(three(lakh) + " Lakh")
        if thousand:
            parts.append(three(thousand) + " Thousand")
        if hundred:
            parts.append(three(hundred))
        words = " ".join(parts)

    result = f"{words} Rupees"
    if paise:
        result += f" and {two(paise)} Paise"
    return result + " Only"


def compute_line(item: dict) -> dict:
    """Return computed amounts for a single line item."""
    qty = float(item.get("qty", 0) or 0)
    rate = float(item.get("rate", 0) or 0)
    disc_pct = float(item.get("discount_pct", 0) or 0)
    gst = float(item.get("gst_rate", 0) or 0)

    gross = qty * rate
    discount = gross * disc_pct / 100.0
    taxable = gross - discount
    tax_amount = taxable * gst / 100.0
    total = taxable + tax_amount
    return {
        "gross": gross,
        "discount": discount,
        "taxable": taxable,
        "tax_amount": tax_amount,
        "total": total,
    }


def build_invoice_frame(items: list[dict]) -> pd.DataFrame:
    rows = []
    for it in items:
        c = compute_line(it)
        rows.append({
            "Description": it.get("description", ""),
            "HSN/SAC": it.get("hsn", ""),
            "Qty": float(it.get("qty", 0) or 0),
            "Rate": float(it.get("rate", 0) or 0),
            "Disc %": float(it.get("discount_pct", 0) or 0),
            "Taxable": c["taxable"],
            "GST %": float(it.get("gst_rate", 0) or 0),
            "Tax": c["tax_amount"],
            "Total": c["total"],
        })
    return pd.DataFrame(rows)


def invoice_totals(items: list[dict], intra_state: bool) -> dict:
    taxable = sum(compute_line(it)["taxable"] for it in items)
    tax = sum(compute_line(it)["tax_amount"] for it in items)
    grand = taxable + tax
    rounded = round(grand)
    round_off = rounded - grand
    half_tax = tax / 2.0
    return {
        "taxable": taxable,
        "tax": tax,
        "cgst": half_tax if intra_state else 0.0,
        "sgst": half_tax if intra_state else 0.0,
        "igst": 0.0 if intra_state else tax,
        "grand": grand,
        "round_off": round_off,
        "payable": rounded,
    }


def hsn_summary(items: list[dict], intra_state: bool) -> pd.DataFrame:
    """Aggregate tax by HSN code and GST rate (for the GSTR-style summary)."""
    agg: dict[tuple, dict] = {}
    for it in items:
        c = compute_line(it)
        key = (it.get("hsn", "") or "-", float(it.get("gst_rate", 0) or 0))
        d = agg.setdefault(key, {"taxable": 0.0, "tax": 0.0})
        d["taxable"] += c["taxable"]
        d["tax"] += c["tax_amount"]

    rows = []
    for (hsn, rate), d in sorted(agg.items()):
        half = d["tax"] / 2.0
        rows.append({
            "HSN/SAC": hsn,
            "GST %": rate,
            "Taxable": round(d["taxable"], 2),
            "CGST": round(half if intra_state else 0.0, 2),
            "SGST": round(half if intra_state else 0.0, 2),
            "IGST": round(0.0 if intra_state else d["tax"], 2),
            "Total Tax": round(d["tax"], 2),
        })
    return pd.DataFrame(rows)


def invoice_html(meta: dict, items: list[dict], totals: dict,
                 intra_state: bool) -> str:
    """Render a printable, self-contained HTML invoice."""
    df = build_invoice_frame(items)

    rows_html = ""
    for i, r in df.iterrows():
        rows_html += f"""
        <tr>
          <td style="text-align:center">{i + 1}</td>
          <td>{r['Description']}</td>
          <td style="text-align:center">{r['HSN/SAC']}</td>
          <td style="text-align:right">{r['Qty']:g}</td>
          <td style="text-align:right">{r['Rate']:,.2f}</td>
          <td style="text-align:right">{r['Disc %']:g}%</td>
          <td style="text-align:right">{r['Taxable']:,.2f}</td>
          <td style="text-align:right">{r['GST %']:g}%</td>
          <td style="text-align:right">{r['Tax']:,.2f}</td>
          <td style="text-align:right">{r['Total']:,.2f}</td>
        </tr>"""

    if intra_state:
        tax_lines = f"""
          <tr><td>CGST</td><td style="text-align:right">{CURRENCY}{totals['cgst']:,.2f}</td></tr>
          <tr><td>SGST</td><td style="text-align:right">{CURRENCY}{totals['sgst']:,.2f}</td></tr>"""
    else:
        tax_lines = f"""
          <tr><td>IGST</td><td style="text-align:right">{CURRENCY}{totals['igst']:,.2f}</td></tr>"""

    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Invoice {meta['number']}</title>
<style>
  body {{ font-family: Arial, Helvetica, sans-serif; color:#1a1a1a; margin:24px; }}
  .head {{ display:flex; justify-content:space-between; border-bottom:3px solid #2563eb; padding-bottom:12px; }}
  .title {{ font-size:28px; font-weight:bold; color:#2563eb; }}
  .muted {{ color:#666; font-size:13px; }}
  table {{ width:100%; border-collapse:collapse; margin-top:16px; font-size:13px; }}
  th, td {{ border:1px solid #ddd; padding:7px 9px; }}
  th {{ background:#2563eb; color:#fff; text-align:left; }}
  .totbox {{ width:320px; margin-left:auto; margin-top:16px; }}
  .totbox td {{ border:none; padding:4px 8px; }}
  .grand {{ font-size:16px; font-weight:bold; border-top:2px solid #2563eb !important; }}
  .parties {{ display:flex; gap:40px; margin-top:18px; }}
  .party {{ flex:1; }}
  .party h4 {{ margin:0 0 4px; color:#2563eb; }}
  .words {{ margin-top:12px; font-style:italic; }}
  .foot {{ margin-top:40px; display:flex; justify-content:space-between; }}
</style></head>
<body>
  <div class="head">
    <div>
      <div class="title">{meta['seller_name']}</div>
      <div class="muted">{meta['seller_addr']}</div>
      <div class="muted">GSTIN: {meta['seller_gstin']} &nbsp;|&nbsp; {meta['seller_state']}</div>
      <div class="muted">{meta['seller_email']} &nbsp; {meta['seller_phone']}</div>
    </div>
    <div style="text-align:right">
      <div class="title">TAX INVOICE</div>
      <div class="muted">No: <b>{meta['number']}</b></div>
      <div class="muted">Date: {meta['date']}</div>
      <div class="muted">Due: {meta['due_date']}</div>
    </div>
  </div>

  <div class="parties">
    <div class="party">
      <h4>Bill To</h4>
      <div><b>{meta['buyer_name']}</b></div>
      <div class="muted">{meta['buyer_addr']}</div>
      <div class="muted">GSTIN: {meta['buyer_gstin'] or '—'}</div>
      <div class="muted">State: {meta['buyer_state']}</div>
    </div>
    <div class="party">
      <h4>Supply</h4>
      <div class="muted">Place of supply: {meta['buyer_state']}</div>
      <div class="muted">Type: {'Intra-state (CGST+SGST)' if intra_state else 'Inter-state (IGST)'}</div>
      <div class="muted">Reverse charge: {meta['reverse_charge']}</div>
    </div>
  </div>

  <table>
    <thead><tr>
      <th>#</th><th>Description</th><th>HSN/SAC</th><th>Qty</th><th>Rate</th>
      <th>Disc</th><th>Taxable</th><th>GST</th><th>Tax</th><th>Total</th>
    </tr></thead>
    <tbody>{rows_html}</tbody>
  </table>

  <table class="totbox">
    <tr><td>Taxable Value</td><td style="text-align:right">{CURRENCY}{totals['taxable']:,.2f}</td></tr>
    {tax_lines}
    <tr><td>Round Off</td><td style="text-align:right">{CURRENCY}{totals['round_off']:,.2f}</td></tr>
    <tr class="grand"><td>Total Payable</td><td style="text-align:right">{CURRENCY}{totals['payable']:,.2f}</td></tr>
  </table>

  <div class="words"><b>Amount in words:</b> {num_to_words_inr(totals['payable'])}</div>

  <div class="foot">
    <div class="muted">{meta['notes']}</div>
    <div style="text-align:center">
      <div style="height:48px"></div>
      <div>_____________________</div>
      <div class="muted">Authorised Signatory<br>for {meta['seller_name']}</div>
    </div>
  </div>
</body></html>"""


# --------------------------------------------------------------------------- #
# Session state init
# --------------------------------------------------------------------------- #

def init_state():
    if "items" not in st.session_state:
        st.session_state["items"] = [
            {"description": "Consulting services", "hsn": "9983", "qty": 10,
             "rate": 1500.0, "discount_pct": 0.0, "gst_rate": 18.0},
            {"description": "Software license", "hsn": "9973", "qty": 1,
             "rate": 25000.0, "discount_pct": 5.0, "gst_rate": 18.0},
        ]
    if "saved_invoices" not in st.session_state:
        st.session_state["saved_invoices"] = []


# --------------------------------------------------------------------------- #
# UI
# --------------------------------------------------------------------------- #

st.set_page_config(page_title="GST Invoice Generator", page_icon="🧾",
                   layout="wide")
init_state()

st.title("🧾 GST Invoice Generator")
st.caption("Create GST-compliant tax invoices (India) · auto CGST/SGST/IGST · "
           "amount in words · HTML & CSV export — no sign-up, no API keys.")

# ---- Sidebar: seller (your business) ----
with st.sidebar:
    st.header("🏢 Your Business")
    seller_name = st.text_input("Business name", "Acme Solutions Pvt Ltd")
    seller_gstin = st.text_input("GSTIN", "27ABCDE1234F1Z5")
    seller_state = st.selectbox("Your state", list(STATE_CODES.keys()),
                                index=list(STATE_CODES).index("Maharashtra"))
    seller_addr = st.text_area("Address", "12 Industrial Estate, Mumbai 400001")
    seller_email = st.text_input("Email", "billing@acme.example")
    seller_phone = st.text_input("Phone", "+91 98765 43210")
    st.divider()
    st.markdown("**State code:** `%s`" % STATE_CODES[seller_state])
    st.caption("CGST+SGST is applied when buyer is in the same state, "
               "IGST when in a different state.")

tab_create, tab_preview, tab_calc, tab_dash = st.tabs(
    ["📝 Create Invoice", "👁 Preview & Export", "🧮 GST Calculator",
     "📊 Dashboard"])

# =========================================================================== #
# TAB 1 — CREATE
# =========================================================================== #
with tab_create:
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Invoice details")
        inv_number = st.text_input("Invoice number", "INV-2026-001")
        inv_date = st.date_input("Invoice date", date.today())
        due_date = st.date_input("Due date", date.today())
        reverse_charge = st.selectbox("Reverse charge", ["No", "Yes"])
    with c2:
        st.subheader("Bill to (customer)")
        buyer_name = st.text_input("Customer name", "Globex Industries")
        buyer_gstin = st.text_input("Customer GSTIN", "29PQRST5678U1Z2")
        buyer_state = st.selectbox("Customer state", list(STATE_CODES.keys()),
                                   index=list(STATE_CODES).index("Karnataka"))
        buyer_addr = st.text_area("Customer address",
                                  "45 Tech Park, Bengaluru 560100")

    intra_state = (seller_state == buyer_state)
    supply_type = ("🟢 Intra-state → CGST + SGST" if intra_state
                   else "🔵 Inter-state → IGST")
    st.info(f"**Place of supply:** {buyer_state} · {supply_type}")

    st.subheader("Line items")
    st.caption("Edit rows directly. Add or remove rows with the table controls.")

    editor_df = pd.DataFrame(st.session_state["items"])
    edited = st.data_editor(
        editor_df,
        num_rows="dynamic",
        use_container_width=True,
        key="items_editor",
        column_config={
            "description": st.column_config.TextColumn("Description", width="large"),
            "hsn": st.column_config.TextColumn("HSN/SAC"),
            "qty": st.column_config.NumberColumn("Qty", min_value=0.0, step=1.0),
            "rate": st.column_config.NumberColumn("Rate (₹)", min_value=0.0,
                                                  format="%.2f"),
            "discount_pct": st.column_config.NumberColumn("Disc %", min_value=0.0,
                                                          max_value=100.0),
            "gst_rate": st.column_config.SelectboxColumn("GST %", options=GST_RATES),
        },
    )
    st.session_state["items"] = edited.fillna(0).to_dict("records")
    items = st.session_state["items"]

    notes = st.text_area("Notes / terms",
                         "Payment due within 15 days. Thank you for your business!")

    totals = invoice_totals(items, intra_state)

    st.subheader("Computed lines")
    st.dataframe(build_invoice_frame(items), use_container_width=True,
                 hide_index=True)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Taxable value", money(totals["taxable"]))
    if intra_state:
        m2.metric("CGST", money(totals["cgst"]))
        m3.metric("SGST", money(totals["sgst"]))
    else:
        m2.metric("IGST", money(totals["igst"]))
        m3.metric("Round off", money(totals["round_off"]))
    m4.metric("Total payable", money(totals["payable"]))

    st.success(f"**In words:** {num_to_words_inr(totals['payable'])}")

    # Bundle everything into a meta dict and stash it for the preview tab.
    meta = {
        "number": inv_number,
        "date": inv_date.strftime("%d %b %Y"),
        "due_date": due_date.strftime("%d %b %Y"),
        "reverse_charge": reverse_charge,
        "seller_name": seller_name, "seller_gstin": seller_gstin,
        "seller_state": seller_state, "seller_addr": seller_addr,
        "seller_email": seller_email, "seller_phone": seller_phone,
        "buyer_name": buyer_name, "buyer_gstin": buyer_gstin,
        "buyer_state": buyer_state, "buyer_addr": buyer_addr,
        "notes": notes,
    }
    st.session_state["current"] = {
        "meta": meta, "items": items, "totals": totals,
        "intra_state": intra_state,
    }

    if st.button("💾 Save this invoice to dashboard", type="primary"):
        st.session_state["saved_invoices"].append({
            "number": inv_number,
            "date": inv_date.isoformat(),
            "buyer": buyer_name,
            "state": buyer_state,
            "taxable": round(totals["taxable"], 2),
            "tax": round(totals["tax"], 2),
            "payable": totals["payable"],
            "type": "Intra-state" if intra_state else "Inter-state",
        })
        st.toast(f"Saved {inv_number}", icon="✅")

# =========================================================================== #
# TAB 2 — PREVIEW & EXPORT
# =========================================================================== #
with tab_preview:
    cur = st.session_state.get("current")
    if not cur:
        st.warning("Fill in the **Create Invoice** tab first.")
    else:
        meta, items = cur["meta"], cur["items"]
        totals, intra = cur["totals"], cur["intra_state"]

        st.subheader(f"Invoice {meta['number']} — preview")
        html = invoice_html(meta, items, totals, intra)
        st.components.v1.html(html, height=720, scrolling=True)

        st.subheader("GST summary (HSN-wise)")
        st.dataframe(hsn_summary(items, intra), use_container_width=True,
                     hide_index=True)

        st.subheader("Export")
        e1, e2, e3 = st.columns(3)
        with e1:
            st.download_button(
                "⬇ Download HTML invoice",
                data=html.encode("utf-8"),
                file_name=f"{meta['number']}.html",
                mime="text/html",
                use_container_width=True,
            )
            st.caption("Open in a browser → Print → Save as PDF.")
        with e2:
            csv_buf = io.StringIO()
            build_invoice_frame(items).to_csv(csv_buf, index=False)
            st.download_button(
                "⬇ Download line items (CSV)",
                data=csv_buf.getvalue(),
                file_name=f"{meta['number']}_items.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with e3:
            payload = {"meta": meta, "items": items,
                       "totals": {k: round(v, 2) for k, v in totals.items()}}
            st.download_button(
                "⬇ Download JSON",
                data=json.dumps(payload, indent=2),
                file_name=f"{meta['number']}.json",
                mime="application/json",
                use_container_width=True,
            )

# =========================================================================== #
# TAB 3 — GST CALCULATOR
# =========================================================================== #
with tab_calc:
    st.subheader("Quick GST calculator")
    st.caption("Add or remove GST from any amount, with the CGST/SGST split.")

    cc1, cc2, cc3 = st.columns(3)
    with cc1:
        amount = st.number_input("Amount (₹)", min_value=0.0, value=10000.0,
                                 step=100.0)
    with cc2:
        rate = st.selectbox("GST rate (%)", GST_RATES, index=5)
    with cc3:
        mode = st.radio("Amount is", ["Exclusive of GST", "Inclusive of GST"])

    if mode == "Exclusive of GST":
        base = amount
        tax = base * rate / 100.0
        total = base + tax
    else:
        base = amount / (1 + rate / 100.0)
        tax = amount - base
        total = amount

    r1, r2, r3 = st.columns(3)
    r1.metric("Base (taxable)", money(base))
    r2.metric(f"GST @ {rate:g}%", money(tax))
    r3.metric("Total", money(total))

    st.write("**Tax split**")
    s1, s2, s3 = st.columns(3)
    s1.metric("CGST", money(tax / 2), help="Intra-state")
    s2.metric("SGST", money(tax / 2), help="Intra-state")
    s3.metric("IGST", money(tax), help="Inter-state")

    st.divider()
    st.subheader("Rate reference")
    st.dataframe(pd.DataFrame({
        "GST rate": ["0%", "0.25%", "3%", "5%", "12%", "18%", "28%"],
        "Typical goods / services": [
            "Fresh produce, books, healthcare",
            "Rough diamonds, precious stones",
            "Gold, silver, jewellery",
            "Essentials, transport, small restaurants",
            "Processed food, business-class travel, apparel > ₹1000",
            "Most goods & services, electronics, IT",
            "Luxury, automobiles, tobacco, aerated drinks",
        ],
    }), use_container_width=True, hide_index=True)

# =========================================================================== #
# TAB 4 — DASHBOARD
# =========================================================================== #
with tab_dash:
    st.subheader("Saved invoices")
    saved = st.session_state["saved_invoices"]
    if not saved:
        st.info("No invoices saved yet. Create one and hit "
                "**Save this invoice to dashboard**.")
    else:
        df = pd.DataFrame(saved)
        d1, d2, d3, d4 = st.columns(4)
        d1.metric("Invoices", len(df))
        d2.metric("Total billed", money(df["payable"].sum()))
        d3.metric("Total GST", money(df["tax"].sum()))
        d4.metric("Taxable value", money(df["taxable"].sum()))

        st.dataframe(df, use_container_width=True, hide_index=True)

        g1, g2 = st.columns(2)
        with g1:
            st.write("**Billed amount by customer**")
            st.bar_chart(df.groupby("buyer")["payable"].sum())
        with g2:
            st.write("**Supply type split**")
            st.bar_chart(df.groupby("type")["payable"].sum())

        st.write("**GST by destination state**")
        st.bar_chart(df.groupby("state")["tax"].sum())

        full_csv = df.to_csv(index=False)
        st.download_button("⬇ Export all invoices (CSV)", data=full_csv,
                           file_name="invoices_register.csv", mime="text/csv")
        if st.button("🗑 Clear saved invoices"):
            st.session_state["saved_invoices"] = []
            st.rerun()

st.divider()
st.caption("Built with Streamlit · For convenience only — verify figures "
           "against current GST rules before filing. © "
           f"{datetime.now().year}")
