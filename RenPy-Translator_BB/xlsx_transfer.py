# -*- coding: utf-8 -*-
"""Small dependency-free XLSX reader/writer for translation worksheets."""

import os
import posixpath
import zipfile
import xml.etree.ElementTree as ET

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
ET.register_namespace("", NS)
ET.register_namespace("r", REL)


def _column_name(number):
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _cell(ref, value):
    cell = ET.Element("{%s}c" % NS, {"r": ref, "t": "inlineStr"})
    inline = ET.SubElement(cell, "{%s}is" % NS)
    text = ET.SubElement(inline, "{%s}t" % NS)
    if value[:1].isspace() or value[-1:].isspace() or "\n" in value:
        text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    text.text = value
    return cell


def write(path, entries, initial_translations=None, prompt_text=None):
    """Write rows (speaker, original) with an editable Translation column."""
    initial_translations = initial_translations or {}
    sheet = ET.Element("{%s}worksheet" % NS)
    cols = ET.SubElement(sheet, "{%s}cols" % NS)
    for index, width in enumerate((24, 72, 72), 1):
        ET.SubElement(cols, "{%s}col" % NS, {"min": str(index), "max": str(index),
                                              "width": str(width), "customWidth": "1"})
    data = ET.SubElement(sheet, "{%s}sheetData" % NS)
    headers = ("Speaker", "Original", "Translation")
    for row_number, values in enumerate([headers] + [
            (who, original, initial_translations.get((who, original), ""))
            for who, original in entries], 1):
        row = ET.SubElement(data, "{%s}row" % NS, {"r": str(row_number)})
        for column, value in enumerate(values, 1):
            row.append(_cell("%s%d" % (_column_name(column), row_number), str(value or "")))
    ET.SubElement(sheet, "{%s}autoFilter" % NS, {"ref": "A1:C%d" % (len(entries) + 1)})
    prompt_sheet = ET.Element("{%s}worksheet" % NS)
    prompt_data = ET.SubElement(prompt_sheet, "{%s}sheetData" % NS)
    prompt_lines = (prompt_text or "").splitlines() or [""]
    for row_number, line in enumerate(prompt_lines, 1):
        row = ET.SubElement(prompt_data, "{%s}row" % NS, {"r": str(row_number)})
        row.append(_cell("A%d" % row_number, line))
    workbook = ET.Element("{%s}workbook" % NS)
    sheets = ET.SubElement(workbook, "{%s}sheets" % NS)
    ET.SubElement(sheets, "{%s}sheet" % NS, {"name": "Translations", "sheetId": "1",
                                             "{%s}id" % REL: "rId1"})
    if prompt_text:
        ET.SubElement(sheets, "{%s}sheet" % NS, {"name": "Prompt", "sheetId": "2",
                                                 "{%s}id" % REL: "rId2"})
    rels = ET.Element("{%s}Relationships" % PKG_REL)
    ET.SubElement(rels, "{%s}Relationship" % PKG_REL, {"Id": "rId1", "Type": REL + "/officeDocument",
                                                        "Target": "xl/workbook.xml"})
    book_rels = ET.Element("{%s}Relationships" % PKG_REL)
    ET.SubElement(book_rels, "{%s}Relationship" % PKG_REL, {"Id": "rId1", "Type": REL + "/worksheet",
                                                             "Target": "worksheets/sheet1.xml"})
    if prompt_text:
        ET.SubElement(book_rels, "{%s}Relationship" % PKG_REL, {"Id": "rId2", "Type": REL + "/worksheet",
                                                                 "Target": "worksheets/sheet2.xml"})
    content_types = ET.fromstring(b'''<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>''')
    if prompt_text:
        ET.SubElement(content_types, "{%s}Override" % "http://schemas.openxmlformats.org/package/2006/content-types",
                      {"PartName": "/xl/worksheets/sheet2.xml",
                       "ContentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"})
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", ET.tostring(content_types, encoding="utf-8", xml_declaration=True))
        archive.writestr("_rels/.rels", ET.tostring(rels, encoding="utf-8", xml_declaration=True))
        archive.writestr("xl/workbook.xml", ET.tostring(workbook, encoding="utf-8", xml_declaration=True))
        archive.writestr("xl/_rels/workbook.xml.rels", ET.tostring(book_rels, encoding="utf-8", xml_declaration=True))
        archive.writestr("xl/worksheets/sheet1.xml", ET.tostring(sheet, encoding="utf-8", xml_declaration=True))
        if prompt_text:
            archive.writestr("xl/worksheets/sheet2.xml", ET.tostring(prompt_sheet, encoding="utf-8", xml_declaration=True))


def _shared_strings(archive):
    try:
        root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    return ["".join(node.itertext()) for node in root.findall("{%s}si" % NS)]


def _first_sheet_path(archive):
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    sheet = workbook.find("{%s}sheets/{%s}sheet" % (NS, NS))
    if sheet is None:
        raise ValueError("Workbook has no worksheets")
    rel_id = sheet.get("{%s}id" % REL)
    relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    target = next((node.get("Target") for node in relationships.findall("{%s}Relationship" % PKG_REL)
                   if node.get("Id") == rel_id), None)
    if not target:
        raise ValueError("Workbook worksheet relationship is missing")
    return target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))


def read(path):
    """Read the first worksheet and return editor_store-compatible entries."""
    with zipfile.ZipFile(path, "r") as archive:
        shared = _shared_strings(archive)
        try:
            sheet_xml = archive.read(_first_sheet_path(archive))
        except KeyError as exc:
            raise ValueError("Workbook has no first worksheet") from exc
        root = ET.fromstring(sheet_xml)
    rows = []
    for row in root.findall(".//{%s}row" % NS):
        values = {}
        for cell in row.findall("{%s}c" % NS):
            ref = cell.get("r", "")
            column = "".join(ch for ch in ref if ch.isalpha()).upper()
            kind = cell.get("t")
            if kind == "inlineStr":
                value = "".join(cell.find("{%s}is" % NS).itertext()) if cell.find("{%s}is" % NS) is not None else ""
            else:
                node = cell.find("{%s}v" % NS)
                value = node.text if node is not None and node.text is not None else ""
                if kind == "s" and value:
                    value = shared[int(value)]
            values[column] = value
        rows.append(values)
    if not rows:
        return []
    headers = {str(value).strip().lower(): column for column, value in rows[0].items()}
    aliases = {
        "speaker": ("speaker", "говорящий", "说话人", "falante"),
        "original": ("original", "оригинал", "原文", "original"),
        "translation": ("translation", "перевод", "译文", "tradução", "traducao"),
    }
    columns = {}
    for key, names in aliases.items():
        columns[key] = next((headers[name] for name in names if name in headers), None)
    if not columns["original"] or not columns["translation"]:
        raise ValueError("Expected Original and Translation columns")
    result = []
    for row in rows[1:]:
        original = row.get(columns["original"], "").strip()
        translation = row.get(columns["translation"], "").strip()
        if original and translation:
            result.append({"id": str(len(result) + 1),
                           "who": row.get(columns["speaker"], "").strip() if columns["speaker"] else "",
                           "orig": original, "tr": translation})
    return result
