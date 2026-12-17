"""Printable patient prescription generated from an existing EMR visit."""

from html import escape
from io import BytesIO
from pathlib import Path

from app.models import Prescription


def prescription_pdf(rx: Prescription) -> BytesIO:
    # Imported on demand so other endpoints never load the PDF renderer.
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    font = "Helvetica"
    for path in (
        Path("C:/Windows/Fonts/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ):
        if path.is_file():
            font = "HCIS-Text"
            pdfmetrics.registerFont(TTFont(font, str(path)))
            break

    output = BytesIO()
    record = rx.record
    doc = SimpleDocTemplate(
        output,
        title=f"Prescription {rx.prescription_id}",
        author="OrthoRehab HCIS",
        leftMargin=48,
        rightMargin=48,
        topMargin=56,
        bottomMargin=48,
    )
    heading = ParagraphStyle(
        "Title", fontSize=25, leading=30, textColor=colors.HexColor("#123158")
    )
    label_style = ParagraphStyle(
        "Label", fontSize=10, leading=14, textColor=colors.HexColor("#425466")
    )
    details = ParagraphStyle("Value", fontName=font, fontSize=12, leading=17)

    content = [
        Paragraph("ORTHOREHAB HCIS  |  PATIENT COPY", label_style),
        Spacer(1, 10),
        Paragraph("Prescription", heading),
        Spacer(1, 18),
    ]
    for label, value in (
        ("Prescription reference", f"RX-{rx.prescription_id}"),
        ("Patient", record.patient.full_name),
        ("Visit date", record.visit_date.isoformat()),
        ("Visit clinician", record.staff.full_name),
        ("Medication", rx.medication),
        ("Dose", rx.dose),
        ("Frequency", rx.frequency),
        ("Duration", rx.duration),
        ("Instructions", rx.instructions),
    ):
        safe = escape(value or "Not specified").replace("\n", "<br/>")
        content.extend(
            [
                Paragraph(label.upper(), label_style),
                Paragraph(safe, details),
                Spacer(1, 11),
            ]
        )
    content.append(Paragraph("Academic demonstration record.", label_style))
    doc.build(content)
    output.seek(0)
    return output
