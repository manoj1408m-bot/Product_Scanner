import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from xml.sax.saxutils import escape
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
    quantity_measurements: List[Dict[str, Any]] | None = None,
    official_licenses: List[Dict[str, Any]] | None = None,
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
    body_style = ParagraphStyle("NiyamBody", parent=styles["Normal"], fontSize=8.5, leading=11.5, textColor=colors.HexColor("#1E293B"))
    cell_style = ParagraphStyle("NiyamCell", parent=styles["Normal"], fontSize=7.8, leading=10.2, textColor=colors.HexColor("#1E293B"))
    cell_hdr_style = ParagraphStyle("NiyamCellHdr", parent=styles["Normal"], fontSize=7.8, leading=10.2, textColor=colors.white)

    def _p(val: Any, st: ParagraphStyle = cell_style) -> Paragraph:
        txt = "—" if val is None or str(val).strip() == "" else str(val)
        return Paragraph(escape(txt), st)

    story = []
    story.append(Paragraph("NIYAM 360 — Regulatory Compliance Assessment Report", title_style))
    badge_label = "INSPECTOR-REVIEWED PRELIMINARY ASSESSMENT" if report_type == "inspector_reviewed" else "PRELIMINARY REGULATORY ASSESSMENT (AUTOMATED EVIDENCE — NOT OFFICIAL CERTIFICATION)"
    story.append(Paragraph(
        f"Report ID: <b>{report_code}</b> | Investigation: <b>{investigation.get('investigation_code')}</b> | Classification: <b>{badge_label}</b>",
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

    # Extracted Declarations (full text wrapped without silent truncation)
    story.append(Paragraph("1. Extracted Physical Packaging Declarations", h2_style))
    if declarations:
        dec_rows = [[_p("Declaration Field", cell_hdr_style), _p("Extracted Value", cell_hdr_style), _p("Conf.", cell_hdr_style), _p("Side", cell_hdr_style), _p("Manual", cell_hdr_style)]]
        for d in declarations:
            dec_rows.append([
                _p(d.get("field_label", d.get("field_key"))),
                _p(d.get("extracted_value") or "Not available."),
                _p(f"{float(d.get('confidence', 0))*100:.0f}%"),
                _p(d.get("source_side", "front")),
                _p("Yes" if d.get("is_manually_corrected") else "No"),
            ])
        dec_tbl = Table(dec_rows, colWidths=[45 * mm, 70 * mm, 20 * mm, 22 * mm, 21 * mm], repeatRows=1)
        dec_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(dec_tbl)
    else:
        story.append(Paragraph("No label declarations extracted yet.", body_style))

    # Quad-Layer Verification (preserves full values from physical label, DB, online, receipt)
    story.append(Paragraph("2. Quad-Layer Cross-Verification (Physical vs Online Reference)", h2_style))
    matrix = quad_comparison.get("matrix", [])
    if matrix:
        q_rows = [[
            _p("Field", cell_hdr_style),
            _p("Physical Label", cell_hdr_style),
            _p("Barcode DB", cell_hdr_style),
            _p("Online Listing", cell_hdr_style),
            _p("Receipt", cell_hdr_style),
        ]]
        for row in matrix:
            q_rows.append([
                _p(row.get("field", "")),
                _p(row.get("physical_label", "—")),
                _p(row.get("barcode_db", "—")),
                _p(row.get("ecommerce", "—")),
                _p(row.get("receipt", "—")),
            ])
        q_tbl = Table(q_rows, colWidths=[30 * mm, 39 * mm, 39 * mm, 39 * mm, 31 * mm], repeatRows=1)
        q_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(q_tbl)

    # Legal Rule Evaluation Findings (Authority, Regulation, Clause, Version, Evidence & Official Source)
    story.append(Paragraph("3. Evaluated Legal Metrology & Sector Regulations", h2_style))
    if findings:
        f_rows = [[
            _p("Authority & Rule", cell_hdr_style),
            _p("Required Check & Detected", cell_hdr_style),
            _p("Status", cell_hdr_style),
            _p("Ver. & Doc Ref", cell_hdr_style),
            _p("Evidence / Explanation", cell_hdr_style),
        ]]
        for f in findings:
            st_label = f.get("status_display") or f.get("compliance_status") or str(f.get("status", "")).replace("_", " ").upper()
            auth_txt = f"{f.get('government_authority') or 'DoCA'}\n{f.get('rule_code', '')}\n{f.get('legal_reference', '')}"
            req_det = f"Check: {f.get('what_was_checked', '')}\nDetected: {f.get('extracted_value') or 'Not detected'}"
            ver_txt = f"v{f.get('rule_version', 'N/A')}\n{f.get('official_document_ref') or ''}"
            ev_txt = f"{f.get('explanation', '')}\nEvidence: {f.get('supporting_evidence') or 'N/A'}\nSource: {f.get('official_source_url') or 'N/A'}"
            f_rows.append([
                _p(auth_txt),
                _p(req_det),
                _p(st_label),
                _p(ver_txt),
                _p(ev_txt),
            ])
        f_tbl = Table(f_rows, colWidths=[35 * mm, 36 * mm, 24 * mm, 24 * mm, 59 * mm], repeatRows=1)
        f_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0284C7")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 7.2),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(f_tbl)

    if quantity_measurements:
        story.append(Paragraph("3b. Physical Quantity Verification Records", h2_style))
        for qm in quantity_measurements[:5]:
            story.append(Paragraph(
                f"• Declared: <b>{qm.get('declared_net_quantity')} {qm.get('measurement_unit')}</b> ({qm.get('declaration_source') or 'N/A'}) | "
                f"Actual: <b>{qm.get('measured_net_weight')} {qm.get('measurement_unit')}</b> | "
                f"MPE: ±{qm.get('applicable_tolerance')} | Status: <b>{qm.get('evaluation_status') or 'Evaluated'}</b>",
                body_style,
            ))

    if official_licenses:
        story.append(Paragraph("3c. Official Government Licence / Portal Verification", h2_style))
        for lc in official_licenses:
            story.append(Paragraph(
                f"• <b>{lc.get('authority')}</b> ({lc.get('license_type')}): Detected: <b>{lc.get('detected_number') or 'None'}</b> | "
                f"Status: <b>{lc.get('verification_status')}</b> | Portal: {lc.get('portal_url')}",
                body_style,
            ))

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
        "<i>Regulatory Disclaimer: This automated report is a preliminary regulatory assessment for investigative and compliance assistance only. "
        "It does not constitute an official government inspection order, statutory certification, or endorsement seal. "
        "External database discrepancies, OCR detections, and automated findings require verification by an authorized officer or official portal.</i>",
        sub_style,
    ))

    doc.build(story)

    # Compute SHA-256 checksum
    sha = hashlib.sha256()
    with open(output_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(8192), b""):
            sha.update(chunk)
    return sha.hexdigest()
