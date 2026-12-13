"""Office files of an activity, written with the standard library only (OOXML is zipped XML).

GET /api/activities/{id}/export?format=pptx  → one 16:9 slide with the four-column slide table (as on the 報告 tab)
GET /api/activities/{id}/export?format=docx  → a Word report: the slide table's four sections, then each Impact
GET /api/activities/{id}/export?format=xlsx  → a workbook: the slide table, then one sheet per Data category
(GET /api/activities/{id}/export without a format stays the JSON export.)

Everything comes from the same places as the 報告 tab: the slide cells (edits included, slide_report.cells) and the
activity's records (excluded and integrated records left out). Nothing is sent anywhere.
"""
import re
import urllib.parse
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

import slide_report
import survey_usage
from localization import display_text, field_label, t

FONT = "Microsoft JhengHei"
GREEN, PALE, LINE = "7CCF3A", "EEF7E8", "CFE9BD"
BAND, LOGO_BOX = "3AA9CB", "E6F3F8"  # title and footer band, the light box at the band's right end (for the client's logo)
SHEETS = (("stakeholders", "利害關係人"), ("inputs", "投入"), ("outputs", "產出"), ("impact", "衝擊"), ("observations", "觀察紀錄"))
MIME = {"pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
_BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_MARKER = re.compile(r"\s*\[\d+\]")
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


def x(text):
    return escape(_BAD_XML.sub("", str(text)), {'"': "&quot;"})


def _zip(parts):
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return out.getvalue()


def _types(defaults, overrides):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            + "".join(f'<Default Extension="{e}" ContentType="{c}"/>' for e, c in defaults)
            + "".join(f'<Override PartName="{p}" ContentType="{c}"/>' for p, c in overrides) + "</Types>")


def _rels(items):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="{PKG}">'
            + "".join(f'<Relationship Id="{i}" Type="{REL}/{kind}" Target="{target}"/>' for i, kind, target in items)
            + "</Relationships>")


def records(activity, category):
    return [r for r in activity["records"] if r["category"] == category and r["review_status"] not in ("excluded", "integrated") and survey_usage.reportable(r)]


def _field_name(activity, key):
    return (activity.get("field_labels") or {}).get(key) or field_label(key, "zh-TW")


# ---------------------------------------------------------------- PowerPoint

def _p_runs(text, size, bold=False, color="1B1B1B"):
    lines = str(text).split("\n") or [""]
    run = (f'<a:rPr lang="zh-TW" sz="{size}" b="{int(bold)}" dirty="0"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
           f'<a:latin typeface="{FONT}"/><a:ea typeface="{FONT}"/></a:rPr>')
    return "".join(f'<a:p><a:r>{run}<a:t>{x(line)}</a:t></a:r></a:p>' if line else
                   f'<a:p><a:endParaRPr lang="zh-TW" sz="{size}"/></a:p>' for line in lines)


def _cell(text, size, fill, bold=False, color="1B1B1B", center=False):
    borders = "".join(f'<a:{side} w="9525"><a:solidFill><a:srgbClr val="{LINE}"/></a:solidFill></a:{side}>' for side in ("lnL", "lnR", "lnT", "lnB"))
    body = _p_runs(text, size, bold, color)
    if center:
        body = body.replace("<a:p>", '<a:p><a:pPr algn="ctr"/>')
    return (f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>{body}</a:txBody>'
            f'<a:tcPr marL="91440" marR="91440" marT="45720" marB="45720">{borders}<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill></a:tcPr></a:tc>')


THEME = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Fieldnote"><a:themeElements>'
         '<a:clrScheme name="Fieldnote"><a:dk1><a:srgbClr val="1B1B1B"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
         '<a:dk2><a:srgbClr val="16323C"/></a:dk2><a:lt2><a:srgbClr val="EEF7E8"/></a:lt2><a:accent1><a:srgbClr val="7CCF3A"/></a:accent1>'
         '<a:accent2><a:srgbClr val="138A9E"/></a:accent2><a:accent3><a:srgbClr val="F2A93B"/></a:accent3><a:accent4><a:srgbClr val="5B6B73"/></a:accent4>'
         '<a:accent5><a:srgbClr val="3F7FBF"/></a:accent5><a:accent6><a:srgbClr val="9C5BB5"/></a:accent6><a:hlink><a:srgbClr val="138A9E"/></a:hlink>'
         '<a:folHlink><a:srgbClr val="5B6B73"/></a:folHlink></a:clrScheme>'
         f'<a:fontScheme name="Fieldnote"><a:majorFont><a:latin typeface="{FONT}"/><a:ea typeface="{FONT}"/><a:cs typeface=""/></a:majorFont>'
         f'<a:minorFont><a:latin typeface="{FONT}"/><a:ea typeface="{FONT}"/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
         '<a:fmtScheme name="Fieldnote"><a:fillStyleLst>' + '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>' * 3 + '</a:fillStyleLst>'
         '<a:lnStyleLst>' + '<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>' * 3 + '</a:lnStyleLst>'
         '<a:effectStyleLst>' + '<a:effectStyle><a:effectLst/></a:effectStyle>' * 3 + '</a:effectStyleLst>'
         '<a:bgFillStyleLst>' + '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>' * 3 + '</a:bgFillStyleLst>'
         '</a:fmtScheme></a:themeElements></a:theme>')
NS_P = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        f'xmlns:r="{REL}" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
EMPTY_TREE = ('<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
              '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')


def _rect(shape_id, name, x0, y0, cx, cy, fill, text="", size=0):
    body = (f'<p:txBody><a:bodyPr wrap="square" lIns="457200" anchor="ctr"/><a:lstStyle/>{_p_runs(text, size, True, "FFFFFF")}</p:txBody>'
            if text else '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="zh-TW"/></a:p></p:txBody>')
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="{name}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{x0}" y="{y0}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr>{body}</p:sp>')


def pptx(activity, cell_map):
    """Client layout: a blue title band with a light logo box at its right, the green-headed four-column table on
    pale green, and a blue footer band."""
    width, height = 12192000, 6858000
    band_h, foot_h, head_h, logo_w = 1005840, 411480, 320040, 1188720
    widths = [int(width * share) for share in (.16, .17, .33, .34)]
    widths[-1] = width - sum(widths[:-1])
    body_h = height - band_h - foot_h - head_h
    title = activity.get("activity_name") or ""
    head = "".join(_cell(slide_report.HEADINGS[c], 1400, GREEN, True, "FFFFFF", True) for c in slide_report.CELLS)
    body = "".join(_cell(cell_map[c]["text"], 1050, PALE, color="404040") for c in slide_report.CELLS)
    table = (f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="5" name="{x(t("export.slide_table", "zh-TW"))}"/>'
             '<p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
             f'<p:xfrm><a:off x="0" y="{band_h}"/><a:ext cx="{width}" cy="{head_h + body_h}"/></p:xfrm>'
             '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl><a:tblPr firstRow="1"/>'
             '<a:tblGrid>' + "".join(f'<a:gridCol w="{w}"/>' for w in widths) + '</a:tblGrid>'
             f'<a:tr h="{head_h}">{head}</a:tr><a:tr h="{body_h}">{body}</a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame>')
    heading = (_rect(2, "Title", 0, 0, width - logo_w, band_h, BAND, title, 2800)
               + _rect(3, "Logo", width - logo_w, 0, logo_w, band_h, LOGO_BOX)
               + _rect(4, "Footer", 0, height - foot_h, width, foot_h, BAND))
    slide = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sld {NS_P}><p:cSld>{EMPTY_TREE}{heading}{table}</p:spTree></p:cSld>'
             '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')
    master = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldMaster {NS_P}><p:cSld>{EMPTY_TREE}</p:spTree></p:cSld>'
              '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" '
              'accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
              '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>')
    layout = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldLayout {NS_P} type="blank" preserve="1"><p:cSld name="Blank">'
              f'{EMPTY_TREE}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')
    presentation = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:presentation {NS_P}>'
                    '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
                    '<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst>'
                    f'<p:sldSz cx="{width}" cy="{height}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
    pml = "application/vnd.openxmlformats-officedocument.presentationml"
    return _zip({
        "[Content_Types].xml": _types([], [("/ppt/presentation.xml", f"{pml}.presentation.main+xml"), ("/ppt/slides/slide1.xml", f"{pml}.slide+xml"),
                                           ("/ppt/slideLayouts/slideLayout1.xml", f"{pml}.slideLayout+xml"),
                                           ("/ppt/slideMasters/slideMaster1.xml", f"{pml}.slideMaster+xml"),
                                           ("/ppt/theme/theme1.xml", "application/vnd.openxmlformats-officedocument.theme+xml")]),
        "_rels/.rels": _rels([("rId1", "officeDocument", "ppt/presentation.xml")]),
        "ppt/presentation.xml": presentation,
        "ppt/_rels/presentation.xml.rels": _rels([("rId1", "slideMaster", "slideMasters/slideMaster1.xml"), ("rId2", "slide", "slides/slide1.xml"),
                                                  ("rId3", "theme", "theme/theme1.xml")]),
        "ppt/slides/slide1.xml": slide,
        "ppt/slides/_rels/slide1.xml.rels": _rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")]),
        "ppt/slideLayouts/slideLayout1.xml": layout,
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": _rels([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")]),
        "ppt/slideMasters/slideMaster1.xml": master,
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": _rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "theme", "../theme/theme1.xml")]),
        "ppt/theme/theme1.xml": THEME,
    })


# ---------------------------------------------------------------- Word

def _w_par(text, size=22, bold=False, color=None, space_after=80, shade=None):
    props = (f'<w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}"/>' + ("<w:b/>" if bold else "")
             + (f'<w:color w:val="{color}"/>' if color else "") + f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr>')
    shading = f'<w:shd w:val="clear" w:color="auto" w:fill="{shade}"/>' if shade else ""
    ppr = f'<w:pPr>{shading}<w:spacing w:after="{space_after}"/></w:pPr>'
    return f'<w:p>{ppr}<w:r>{props}<w:t xml:space="preserve">{x(text)}</w:t></w:r></w:p>'


def docx(activity, cell_map):
    parts = [_w_par(activity.get("activity_name") or "", 36, True, space_after=120)]
    meta = " · ".join(v for v in (activity.get("project_name") or (activity.get("project") or {}).get("name"),
                                  activity.get("activity_date"), activity.get("reporting_period"), activity.get("organization_name")) if v)
    if meta:
        parts.append(_w_par(meta, 20, color="5B6B73", space_after=240))
    for cell in slide_report.CELLS:
        parts.append(_w_par(slide_report.HEADINGS[cell], 28, True, "FFFFFF", 120, GREEN))
        parts += [_w_par(line, 22) for line in cell_map[cell]["text"].split("\n")]
        parts.append(_w_par("", 22))
    impacts = [r for r in records(activity, "impact") if r["review_status"] == "confirmed" and not survey_usage.is_rating(r)]
    if impacts:
        parts.append(_w_par(t("export.impact_details", "zh-TW"), 28, True, space_after=160))
        for record in impacts:
            parts.append(_w_par(record["title"], 24, True, space_after=80))
            for key in ("evaluation_notes", "quantitative_results", "evaluation_method", "limitations", "evidence_reference"):
                value = (record["fields"].get(key) or "")
                if key == "evaluation_notes":
                    value = _MARKER.sub("", value)
                if str(value).strip():
                    parts.append(_w_par(_field_name(activity, key), 20, True, "5B6B73", 40))
                    parts += [_w_par(line, 21) for line in display_text(value, field=key).split("\n")]
            parts.append(_w_par("", 22))
    body = "".join(parts) + ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
                             '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>')
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="{REL}"><w:body>{body}</w:body></w:document>')
    return _zip({
        "[Content_Types].xml": _types([], [("/word/document.xml", "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml")]),
        "_rels/.rels": _rels([("rId1", "officeDocument", "word/document.xml")]),
        "word/document.xml": document,
    })


# ---------------------------------------------------------------- Excel

def _col(n):
    name = ""
    while n:
        n, rem = divmod(n - 1, 26)
        name = chr(65 + rem) + name
    return name


def _sheet(rows, widths, header=True):
    out = []
    for r, values in enumerate(rows, 1):
        cells = []
        for c, value in enumerate(values, 1):
            ref, style = f"{_col(c)}{r}", (2 if header and r == 1 else 1)
            if value is None or value == "":
                continue
            if type(value) in (int, float):
                cells.append(f'<c r="{ref}" s="{style}"><v>{value}</v></c>')
            else:
                cells.append(f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{x(value)}</t></is></c>')
        out.append(f'<row r="{r}">{"".join(cells)}</row>')
    cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, 1))
    freeze = ('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
              if header and len(rows) > 1 else "")
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'{freeze}<cols>{cols}</cols><sheetData>{"".join(out)}</sheetData></worksheet>')


STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
          f'<fonts count="3"><font><sz val="11"/><name val="{FONT}"/></font><font><sz val="11"/><name val="{FONT}"/></font>'
          f'<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="{FONT}"/></font></fonts>'
          '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
          f'<fill><patternFill patternType="solid"><fgColor rgb="FF{GREEN}"/><bgColor indexed="64"/></patternFill></fill></fills>'
          '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
          '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
          '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
          '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
          '<xf numFmtId="0" fontId="2" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>'
          '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def xlsx(activity, cell_map):
    sheets = [("簡報表", [[slide_report.HEADINGS[c] for c in slide_report.CELLS], [cell_map[c]["text"] for c in slide_report.CELLS]], [40, 45, 55, 70])]
    status = {"confirmed": "已確認", "pending_review": "待審核"}
    for category, name in SHEETS:
        rows = records(activity, category)
        keys = list(dict.fromkeys(k for r in rows for k, v in r["fields"].items() if v not in (None, "") and k != "evidence_reference"))
        table = [["標題", "審核狀態", *[_field_name(activity, k) for k in keys], "來源"]]
        for r in rows:
            values = [r["fields"].get(k) for k in keys]
            table.append([r["title"], status.get(r["review_status"], r["review_status"]),
                          *[v if type(v) in (int, float) else (display_text(v, field=k) if v not in (None, "") else None) for k, v in zip(keys, values)],
                          (r.get("source") or {}).get("label") or ""])
        sheets.append((name, table, [36, 10, *[18] * len(keys), 24]))
    sml = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{REL}"><sheets>'
                + "".join(f'<sheet name="{x(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, (name, _, _) in enumerate(sheets, 1))
                + "</sheets></workbook>")
    parts = {
        "[Content_Types].xml": _types([], [("/xl/workbook.xml", f"{sml}.sheet.main+xml"), ("/xl/styles.xml", f"{sml}.styles+xml")]
                                      + [(f"/xl/worksheets/sheet{i}.xml", f"{sml}.worksheet+xml") for i in range(1, len(sheets) + 1)]),
        "_rels/.rels": _rels([("rId1", "officeDocument", "xl/workbook.xml")]),
        "xl/workbook.xml": workbook,
        "xl/_rels/workbook.xml.rels": _rels([(f"rId{i}", "worksheet", f"worksheets/sheet{i}.xml") for i in range(1, len(sheets) + 1)]
                                            + [(f"rId{len(sheets) + 1}", "styles", "styles.xml")]),
        "xl/styles.xml": STYLES,
    }
    for i, (_, rows, widths) in enumerate(sheets, 1):
        parts[f"xl/worksheets/sheet{i}.xml"] = _sheet(rows, widths)
    return _zip(parts)


BUILDERS = {"pptx": pptx, "docx": docx, "xlsx": xlsx}


def dispatch(db, method, path, query, api):
    match = re.fullmatch(r"/api/activities/(act_[a-f0-9]+)/export", path)
    if not match or "format" not in query:  # without a format: the JSON export (server.py)
        return None
    if method != "GET":
        raise api.RequestError("err.method_not_supported", 405)
    kind = query.get("format")
    if kind not in BUILDERS:
        raise api.RequestError("export.err.format")
    activity = api.get_activity(db, match[1])
    content = BUILDERS[kind](activity, slide_report.cells(db, activity))
    name = re.sub(r'[\\/:*?"<>|\s]+', "_", activity.get("activity_name") or "activity").strip("_")[:80] or "activity"
    disposition = f"attachment; filename=\"activity.{kind}\"; filename*=UTF-8''{urllib.parse.quote(name)}.{kind}"
    return content, MIME[kind], [("Content-Disposition", disposition)]
