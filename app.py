"""
Streamlit frontend for the solar quotation application.

Keep solar_catalog.xlsx, app.py and quote.py in the same repository directory.
Set GROQ_API_KEY in Streamlit secrets (or as an environment variable) to enable
the optional AI explanation.
"""

from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import streamlit as st

from quote import QuotationError, generate_quote, generate_quote_explanation


st.set_page_config(
    page_title="Solar Quotation Generator",
    page_icon="☀️",
    layout="wide",
)

st.title("☀️ Solar Quotation Generator")
st.caption("Generate an itemized solar quotation using your Excel product catalogue.")

with st.sidebar:
    st.header("System requirements")
    capacity_kw = st.number_input(
        "Requested DC capacity (kW)",
        min_value=0.1,
        max_value=500.0,
        value=10.0,
        step=0.1,
        help="This is checked against panel count × selected catalogue panel wattage.",
    )
    num_panels = st.number_input(
        "Number of solar panels",
        min_value=1,
        max_value=1000,
        value=16,
        step=1,
    )
    system_label = st.selectbox(
        "System type",
        ["Hybrid", "On-Grid", "Isolated / Off-Grid"],
    )
    battery_required = st.checkbox(
        "Include battery storage",
        value=False,
        help="For a preliminary quotation, one compatible 48 V battery module is included. "
             "Proper battery sizing requires load and backup-duration information.",
    )
    generate_button = st.button("Generate quotation", type="primary", use_container_width=True)

system_type = {
    "Hybrid": "hybrid",
    "On-Grid": "ongrid",
    "Isolated / Off-Grid": "isolated",
}[system_label]

st.info(
    "The backend selects the highest-wattage panel in the catalogue, then checks the "
    "requested capacity against the panel count. If they differ by more than 5%, "
    "the application asks you to correct the inputs."
)

if generate_button:
    try:
        quote = generate_quote(
            capacity_kw=float(capacity_kw),
            num_panels=int(num_panels),
            system_type=system_type,
            battery_required=bool(battery_required),
        )
        st.session_state["latest_quote"] = quote
        st.session_state["latest_explanation"] = None
    except (QuotationError, FileNotFoundError) as exc:
        st.session_state.pop("latest_quote", None)
        st.error(str(exc))
    except Exception as exc:
        st.session_state.pop("latest_quote", None)
        st.exception(exc)


def make_pdf(quote: dict) -> bytes:
    """Create a simple quotation PDF from backend results."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    )

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        rightMargin=16 * mm, leftMargin=16 * mm,
        topMargin=16 * mm, bottomMargin=16 * mm,
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Solar System Quotation", styles["Title"]),
        Paragraph(f"Date: {date.today().isoformat()}", styles["Normal"]),
        Paragraph(
            f"System: {quote['system_type'].title()} | "
            f"DC capacity: {quote['actual_capacity_kw']:.3f} kW | "
            f"Panels: {quote['num_panels']}",
            styles["Normal"],
        ),
        Spacer(1, 8 * mm),
    ]

    table_data = [["Component", "Brand / Model", "Qty", "Unit price", "Subtotal"]]
    for item in quote["components"]:
        title = " ".join(part for part in [item["brand"], item["model"]] if part).strip()
        table_data.append([
            item["category"],
            title or item["category"],
            str(item["quantity"]),
            f"{quote['currency']} {item['unit_price']:,.2f}",
            f"{quote['currency']} {item['subtotal']:,.2f}",
        ])
    table = Table(table_data, repeatRows=1, colWidths=[27*mm, 65*mm, 15*mm, 35*mm, 35*mm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17365D")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([table, Spacer(1, 6 * mm)])
    summary = [
        ["Subtotal", f"{quote['currency']} {quote['subtotal']:,.2f}"],
        [f"Tax ({quote['tax_rate_pct']:g}%)", f"{quote['currency']} {quote['tax']:,.2f}"],
        ["Grand total", f"{quote['currency']} {quote['total_cost']:,.2f}"],
        ["Quote validity", f"{quote['quote_valid_days']} days"],
    ]
    summary_table = Table(summary, colWidths=[120*mm, 55*mm], hAlign="RIGHT")
    summary_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#EAF0F6")),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("PADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph(
        "Note: This is a preliminary catalogue-based quotation. Final design and "
        "electrical compatibility must be verified against manufacturer datasheets "
        "and site conditions.",
        styles["Italic"],
    ))
    doc.build(story)
    return buffer.getvalue()


quote = st.session_state.get("latest_quote")
if quote:
    st.divider()
    st.subheader("Quotation summary")

    metric_cols = st.columns(4)
    metric_cols[0].metric("Requested capacity", f"{quote['requested_capacity_kw']:.2f} kW")
    metric_cols[1].metric("Actual DC capacity", f"{quote['actual_capacity_kw']:.3f} kW")
    metric_cols[2].metric("Solar panels", str(quote["num_panels"]))
    metric_cols[3].metric("System", quote["system_type"].title())

    st.subheader("Selected components")
    display_rows = []
    for item in quote["components"]:
        display_rows.append({
            "Category": item["category"],
            "Brand": item["brand"],
            "Model": item["model"],
            "Quantity": item["quantity"],
            "Unit": item["unit"],
            "Unit price (PKR)": item["unit_price"],
            "Subtotal (PKR)": item["subtotal"],
            "Warranty (years)": item["warranty_yrs"],
        })
    st.dataframe(display_rows, use_container_width=True, hide_index=True)

    total_col, tax_col, validity_col = st.columns(3)
    total_col.metric("Grand total", f"PKR {quote['total_cost']:,.2f}")
    tax_col.metric("Tax", f"PKR {quote['tax']:,.2f}")
    validity_col.metric("Quote validity", f"{quote['quote_valid_days']} days")

    with st.expander("Cost breakdown", expanded=True):
        st.write(f"**Subtotal:** PKR {quote['subtotal']:,.2f}")
        st.write(f"**Tax ({quote['tax_rate_pct']:g}%):** PKR {quote['tax']:,.2f}")
        st.write(f"**Grand total:** PKR {quote['total_cost']:,.2f}")

    if quote["warnings"]:
        st.subheader("Assumptions and engineering checks")
        for warning in quote["warnings"]:
            st.warning(warning)

    st.subheader("AI quotation explanation")
    if st.button("Generate AI explanation", key="ai_explanation"):
        api_key = None
        try:
            api_key = st.secrets.get("GROQ_API_KEY")
        except Exception:
            pass
        st.session_state["latest_explanation"] = generate_quote_explanation(
            quote,
            groq_api_key=api_key,
        )

    explanation = st.session_state.get("latest_explanation")
    if explanation:
        st.markdown(explanation)
    else:
        st.caption("AI explanation is optional. Generate it when your Groq API key is configured.")

    pdf_bytes = make_pdf(quote)
    st.download_button(
        "Download quotation PDF",
        data=pdf_bytes,
        file_name="solar_quotation.pdf",
        mime="application/pdf",
        type="primary",
    )

    with st.expander("Backend result (JSON)"):
        st.json(quote)
else:
    st.markdown(
        """
        ### Getting started
        1. Enter the requested capacity and panel count in the sidebar.
        2. Select the system type and whether battery storage is required.
        3. Click **Generate quotation** to calculate the itemized quotation.
        """
    )
