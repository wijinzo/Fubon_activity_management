"""A owns parse_excel and render_report. Keep the documented signatures."""
from html import escape
from localization import field_label, display_text, SOURCE_LABELS


def parse_excel(file_path, context):
    """Return {records: [...], warnings: [...]}. Never invent extracted values."""
    return {"records": [], "warnings": [
        "Excel saved locally. The parser is not connected; no data was extracted."
    ]}


def render_report(activity, records):
    """Working HTML baseline. Only confirmed records enter the report."""
    confirmed = [r for r in records if r["review_status"] == "confirmed"]
    pending = len(records) - len(confirmed)
    groups = []
    for category in ("stakeholders", "inputs", "outputs", "impact"):
        entries = [r for r in confirmed if r["category"] == category]
        cards = []
        for record in entries:
            fields = "".join(f"<dt>{escape(field_label(k))}</dt><dd>{escape(display_text(v, activity['is_demo'], k))}</dd>"
                             for k, v in record["fields"].items())
            source = record.get("source", {})
            label = source.get("label", "Manual entry")
            cards.append(f'<article><h3>{escape(display_text(record["title"], activity["is_demo"]))}</h3><dl>{fields}</dl><small>Source: {escape(SOURCE_LABELS.get(str(label), str(label)))}</small></article>')
        empty = "No evaluation evidence provided; impact cannot yet be assessed." if category == "impact" else "No confirmed records."
        groups.append(f'<section><h2>{field_label(category)}</h2>{"".join(cards) or f"<p class=empty>{empty}</p>"}</section>')
    demo = '<span class="notice">Synthetic sample data</span>' if activity["is_demo"] else ""
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(display_text(activity['activity_name'], activity['is_demo']))} — Activity report</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f5f8fa;color:#172f3a;font:15px/1.6 "Microsoft JhengHei","Segoe UI",sans-serif}}main{{max-width:1200px;margin:30px auto;padding:40px;background:white}}.eyebrow,small{{color:#526465}}.eyebrow{{text-transform:uppercase;letter-spacing:.15em;font-size:12px}}h1{{font-size:28px;line-height:1.4;margin:15px 0}}h2{{font-size:17px;margin:0 0 20px;border-bottom:3px solid #0095b8;padding-bottom:12px}}h3{{font-size:15px}}.meta{{display:flex;gap:30px;flex-wrap:wrap;margin:25px 0}}.grid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:22px;margin-top:35px}}section{{min-width:0}}article{{padding-bottom:20px;border-bottom:1px solid #dde3df;margin-bottom:20px}}dl{{margin:0}}dt{{color:#526465;font-size:12px;margin-top:10px}}dd{{margin:0;overflow-wrap:anywhere}}.notice{{display:inline-block;padding:3px 8px;background:#eff4f6;color:#576c78;border-radius:4px;font-size:12px}}section:nth-child(even) h2{{border-color:#00a29d}}.empty{{color:#526465;font-style:italic}}footer{{margin-top:35px;padding-top:20px;border-top:1px solid #dde3df;color:#526465;font-size:12px}}@media(max-width:800px){{main{{padding:24px;margin:0}}.grid{{grid-template-columns:1fr 1fr}}}}@media(max-width:480px){{.grid{{grid-template-columns:1fr}}}}@media print{{body{{background:white}}main{{margin:0;padding:0;max-width:none}}.grid{{grid-template-columns:repeat(4,minmax(0,1fr))}}article{{break-inside:avoid}}@page{{size:A4 landscape;margin:12mm}}}}
</style></head><body><main><div class="eyebrow">Activity report</div><h1>{escape(display_text(activity['activity_name'], activity['is_demo']))}</h1>{demo}<div class="meta"><span>Project: {escape(display_text(activity['project_name'], activity['is_demo']))}</span><span>Date: {escape(display_text(activity['activity_date']))}</span></div><div class="grid">{''.join(groups)}</div><footer>Confirmed records only. Pending review: {pending}.</footer></main></body></html>'''
