"""Small synthetic workbook used by browser tests. No client data."""
from io import BytesIO
from zipfile import ZipFile
from xml.sax.saxutils import escape


def make_workbook(date_value="2017-12-21", ordinary_value=8, date1904=False, date_style=False, date_header="活動日期", extra_columns=()):
    sheets = {
        "Outputs": [["活動名稱", date_header, "活動時數", "參與人數", "參與對象", "所屬單位/學校"],
                    ["Film class", date_value, 2, 19, "High school students", "School C"]],
        "Custom": [["School", "Count", "Extra note"], ["School D", ordinary_value, "Preserve this unmapped note"]],
    }
    for label, value in extra_columns:
        sheets["Outputs"][0].append(label)
        sheets["Outputs"][1].append(value)
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    relation = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    result = BytesIO()
    with ZipFile(result, "w") as archive:
        archive.writestr("xl/workbook.xml", f'<workbook xmlns="{namespace}" xmlns:r="{relation}"><workbookPr date1904="{int(date1904)}"/><sheets>' + ''.join(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(sheets, 1)) + '</sheets></workbook>')
        if date_style:
            archive.writestr("xl/styles.xml", f'<styleSheet xmlns="{namespace}"><cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>')
        archive.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + ''.join(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml" Type="{relation}/worksheet"/>' for i in range(1, len(sheets) + 1)) + '</Relationships>')
        for i, rows in enumerate(sheets.values(), 1):
            xml_rows = []
            for number, values in enumerate(rows, 1):
                cells = []
                for column, value in enumerate(values):
                    address = f"{chr(65 + column)}{number}"
                    style = ' s="1"' if date_style and i == 1 and column == 1 and number == 2 else ''
                    if isinstance(value, (int, float)):
                        cells.append(f'<c r="{address}"{style}><v>{value}</v></c>')
                    else:
                        cells.append(f'<c r="{address}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
                xml_rows.append(f'<row r="{number}">{"".join(cells)}</row>')
            archive.writestr(f"xl/worksheets/sheet{i}.xml", f'<worksheet xmlns="{namespace}"><sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
    return result.getvalue()
