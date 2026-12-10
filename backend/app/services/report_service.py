import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_investigation_pdf(
    output_path: Path,
    investigation: Dict[str, Any],
    declarations: List[Dict[str, Any]],
    findings: List[Dict[str, Any]],
    quad_comparison: Dict[str, Any],
    forensics: List[Dict[str, Any]],
    reviews: List[Dict[str, Any]],
    report_code: str,
    report_type: str,
    verification_token: str,
    images: List[Dict[str, Any]] | None = None,
) -> str:
    """
    Generate an evidence-based PDF investigation report using ReportLab
    and return its SHA-256 checksum.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("NiyamTitle", parent=styles["Heading1"], fontSize=18, textColor=colors.HexColor("#0F172A"), spaceAfter=4)
    sub_style = ParagraphStyle("NiyamSub", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#475569"), spaceAfter=10)
    h2_style = ParagraphStyle("NiyamH2", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#0284C7"), spaceBefore=10, spaceAfter=6)
    body_style = ParagraphStyle("NiyamBody", parent=styles["Normal"], fontSize=9, leading=12, textColor=colors.HexColor("#1E293B"))

    story = []
    story.append(Paragraph("NIYAM 360 — Regulatory Compliance Investigation Report", title_style))
    badge_label = "INSPECTOR-REVIEWED REPORT" if report_type == "inspector_reviewed" else "PRELIMINARY AUTOMATED REPORT (REQUIRES HUMAN VERIFICATION)"
    story.append(Paragraph(
        f"Report ID: <b>{report_code}</b> | Investigation: <b>{investigation.get('investigation_code')}</b> | Status Classification: <b>{badge_label}</b>",
        sub_style,
    ))

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    meta_rows = [
        ["Product / Investigation", str(investigation.get("title", "N/A")), "Barcode / GTIN", str(investigation.get("barcode") or "Not provided")],
        ["Predicted Category", str(investigation.get("category") or "Unclassified"), "Overall Status", str(investigation.get("overall_status", "pending")).replace("_", " ").title()],
        ["Declaration Coverage", f"{investigation.get('declaration_coverage', 0)}%", "Generated At", generated_at],
        ["Verification Token", verification_token, "Demo Data", "Yes (Simulated Demo)" if investigation.get("is_demo") else "No (Live Investigation)"],
    ]
    meta_table = Table(meta_rows, colWidths=[35 * mm, 55 * mm, 35 * mm, 53 * mm])
    meta_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F1F5F9")),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, 6))

    # Extracted Declarations
    story.append(Paragraph("1. Extracted Label Declarations", h2_style))
    if declarations:
        dec_rows = [["Declaration Field", "Extracted Value", "Confidence", "Side", "Corrected"]]
        for d in declarations:
            dec_rows.append([
                str(d.get("field_label", d.get("field_key"))),
                str(d.get("extracted_value") or "—")[:65],
                f"{float(d.get('confidence', 0))*100:.0f}%",
                str(d.get("source_side", "front")),
                "Yes" if d.get("is_manually_corrected") else "No",
            ])
        dec_tbl = Table(dec_rows, colWidths=[45 * mm, 70 * mm, 22 * mm, 20 * mm, 21 * mm])
        dec_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(dec_tbl)
    else:
        story.append(Paragraph("No label declarations extracted yet.", body_style))

    # Quad-Layer Verification
    story.append(Paragraph("2. Quad-Layer Verification Comparison", h2_style))
    matrix = quad_comparison.get("matrix", [])
    if matrix:
        q_rows = [["Field", "Physical Label", "Barcode DB", "Online Listing", "Receipt"]]
        for row in matrix:
            q_rows.append([
                str(row.get("field", ""))[:22],
                str(row.get("physical_label", "—"))[:28],
                str(row.get("barcode_db", "—"))[:28],
                str(row.get("ecommerce", "—"))[:28],
                str(row.get("receipt", "—"))[:24],
            ])
        q_tbl = Table(q_rows, colWidths=[30 * mm, 39 * mm, 39 * mm, 39 * mm, 31 * mm])
        q_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(q_tbl)

    # Legal Rule Evaluation Findings
    story.append(Paragraph("3. Evaluated Legal Metrology & Sector Rules", h2_style))
    if findings:
        f_rows = [["Rule Code", "Check", "Status", "Ver.", "Explanation / Guidance"]]
        for f in findings:
            f_rows.append([
                str(f.get("rule_code", "")),
                Paragraph(str(f.get("what_was_checked", ""))[:60], body_style),
                str(f.get("status", "")).replace("_", " ").upper(),
                str(f.get("rule_version", "")),
                Paragraph(str(f.get("explanation", ""))[:140], body_style),
            ])
        f_tbl = Table(f_rows, colWidths=[30 * mm, 38 * mm, 30 * mm, 14 * mm, 66 * mm])
        f_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0284C7")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(f_tbl)

    # Forensics & Reviews
    if forensics:
        story.append(Paragraph("4. Label Forensic Indicators (Potential Findings)", h2_style))
        for fr in forensics:
            story.append(Paragraph(
                f"• <b>{fr.get('indicator_type')}</b> ({float(fr.get('confidence', 0))*100:.0f}%): {fr.get('description')}",
                body_style,
            ))

    if reviews:
        story.append(Paragraph("5. Inspector Review Decisions", h2_style))
        for rv in reviews:
            story.append(Paragraph(
                f"• Decision: <b>{rv.get('decision')}</b> — {rv.get('rationale')}",
                body_style,
            ))

    # Captured Product Images (thumbnails)
    valid_imgs = [im for im in (images or []) if im.get("file_path") and Path(im["file_path"]).exists()]
    if valid_imgs:
        story.append(Paragraph("6. Captured Packaging Evidence Images", h2_style))
        img_cells = []
        cap_cells = []
        for im in valid_imgs[:3]:
            try:
                img_cells.append(RLImage(im["file_path"], width=52 * mm, height=34 * mm, kind="proportional"))
                cap_cells.append(f"{str(im.get('side', 'front')).upper()} (Quality: {im.get('quality_score', 0)}/100)")
            except Exception:
                pass
        if img_cells:
            img_tbl = Table([img_cells, cap_cells], colWidths=[58 * mm] * len(img_cells))
            img_tbl.setStyle(TableStyle([
                ("FONTSIZE", (0, 1), (-1, 1), 7.5),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(img_tbl)

    # Non-PII QR Verification Block
    story.append(Spacer(1, 8))
    qr_widget = qr.QrCodeWidget(f"NIYAM360-VERIFY:{verification_token}")
    bounds = qr_widget.getBounds()
    qw = bounds[2] - bounds[0]
    qh = bounds[3] - bounds[1]
    qr_drawing = Drawing(45, 45, transform=[45.0 / qw, 0, 0, 45.0 / qh, 0, 0])
    qr_drawing.add(qr_widget)
    qr_tbl = Table([[
        qr_drawing,
        Paragraph(
            f"<b>Report Verification (Non-PII)</b><br/>Token: {verification_token}<br/>Verify authenticity via /api/reports/verify/{verification_token}",
            body_style,
        ),
    ]], colWidths=[18 * mm, 160 * mm])
    qr_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")), ("PADDING", (0, 0), (-1, -1), 5)]))
    story.append(qr_tbl)

    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "<i>Legal Notice: Passing evaluated automated checks does not certify full legal compliance. "
        "External database discrepancies and forensic indicators remain potential findings until verified by an authorized inspector.</i>",
        sub_style,
    ))

    doc.build(story)

    # Compute SHA-256 checksum
    sha = hashlib.sha256()
    with open(output_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(8192), b""):
            sha.update(chunk)
    return sha.hexdigest()
