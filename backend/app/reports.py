"""PDFs contain recorded facts only; no generated medical prose."""
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def screening_pdf(record: dict, storage_dir) -> bytes:
    if record["status"] not in ("completed", "partially_failed", "failed"):
        raise ValueError("Screening is still processing")
    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=(210 * mm, 297 * mm), rightMargin=18 * mm,
                                 leftMargin=18 * mm, topMargin=18 * mm, bottomMargin=20 * mm,
                                 title="FunDora retinal screening report", author="FunDora")
    styles = getSampleStyleSheet()
    styles["Title"].textColor = colors.HexColor("#143A42")
    styles["BodyText"].fontSize = 9
    styles["BodyText"].leading = 13
    parts = []

    def text(value, style="BodyText"):
        return Paragraph(escape(str(value)), styles[style])

    parts.extend([text("FunDora · Retinal screening report", "Title"),
                  text("AI-assisted research screening · not a definitive diagnosis"), Spacer(1, 5 * mm)])
    for label, value in (("Screening", record["id"]), ("Recorded", record["created_at"]),
                         ("Patient reference", record.get("patient_ref") or "Not supplied"),
                         ("Processing", record["status"]), ("Review status", record["review_status"]),
                         ("Review revision", record["revision"])):
        parts.append(text(f"{label}: {value}"))
    latest_review = record["reviews"][-1] if record["reviews"] else None
    for eye in record["eyes"]:
        parts.extend([Spacer(1, 6 * mm), text(f"{eye['eye'].title()} eye", "Heading2")])
        analysis = eye["analysis"]
        path = storage_dir / f"{eye['image_id']}-original.png"
        if path.is_file():
            image = Image(str(path))
            image._restrictSize(75 * mm, 70 * mm)
            cells = [image]
            cam_path = storage_dir / f"{eye['image_id']}-cam.png"
            if eye.get("cam_url") and cam_path.is_file():
                cam = Image(str(cam_path))
                cam._restrictSize(75 * mm, 70 * mm)
                cells.append(cam)
            table = Table([cells], hAlign="LEFT")
            table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
            parts.extend([table, text("Stored image; attention map where available. Attention is not confirmed lesion detection.")])
        if not analysis:
            parts.append(text("AI analysis unavailable. No AI classification is recorded."))
        else:
            quality = analysis["quality"]
            parts.append(text(f"Image quality: {'gradable' if quality['gradable'] else 'ungradable — recapture/review required'}"))
            parts.append(text(f"Quality issues: {', '.join(quality.get('issues', [])) or 'None recorded'}"))
            parts.append(text(f"AI grade: {analysis.get('grade') or 'Not available'}"))
            parts.append(text(f"Uncertainty: {analysis.get('uncertainty') or 'Not available'}"))
            parts.append(text(f"Model artifact: {analysis['model_version']}"))
            parts.append(text(f"Inference pipeline: {analysis.get('pipeline_version') or 'Version was not recorded'}"))
        if latest_review:
            for correction in latest_review["eye_results"]:
                if correction["image_id"] == eye["image_id"]:
                    parts.append(text(f"Clinician recorded grade: {correction.get('grade') or 'Not assigned'}"))
                    parts.append(text(f"Clinician comment: {correction.get('comment', '')}"))
    parts.extend([Spacer(1, 5 * mm), text("Review and follow-up", "Heading2")])
    referral = record.get("referral")
    parts.append(text(f"Screening recommendation: {referral['category']}" if referral else "No validated automated referral recommendation is recorded; clinician assessment is required."))
    if latest_review:
        parts.append(text(f"Reviewer: {latest_review['reviewer_id']} · {latest_review['created_at']}"))
        parts.append(text(f"Recorded referral status: {latest_review['referral_status']}"))
        parts.append(text(latest_review["comment"]))
    parts.extend([Spacer(1, 5 * mm), text("Limitations", "Heading2"),
                  text("This is a research screening prototype, not a clinically approved autonomous diagnostic system. "
                       "AI outputs require clinical interpretation. An unassessed eye remains unassessed. "
                       "Heatmaps indicate model attention and do not establish lesion presence. No treatment recommendation is provided.")])

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#53656A"))
        canvas.drawString(18 * mm, 12 * mm, "Private screening record")
        canvas.drawRightString(192 * mm, 12 * mm, f"Page {doc.page}")

    document.build(parts, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()
