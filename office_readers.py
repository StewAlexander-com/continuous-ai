"""Office text readers. No macros, formula evaluation or linked content retrieval."""
import os
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

from attachment_formats import CONVERT


def office_program():
    override = os.environ.get("AIDA_SOFFICE")
    candidates = [override] if override else [
        "soffice", "libreoffice", "/Applications/LibreOffice.app/Contents/MacOS/soffice",
        str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "LibreOffice/program/soffice.com")]
    return next((p for name in candidates if (p := shutil.which(name))), None)


def convert(path, dest, progress):
    """Use an isolated local LibreOffice profile for legacy Office and iWork."""
    ext = path.suffix.lower()
    target = CONVERT[ext]
    hint = f"Cannot import this {ext} file. Save or export it as {target} or PDF."
    program = office_program()
    if not program:
        raise ValueError("Local LibreOffice is required. " + hint)
    with path.open('rb') as f:
        signature = f.read(8)
    if ext in (".doc", ".ppt"):
        if signature != bytes.fromhex("D0CF11E0A1B11AE1"):
            raise ValueError(hint)
    else:
        # In particular, never treat an arbitrary .key file as a presentation.
        if not signature.startswith(b"PK"):
            raise ValueError(hint)
        with ZipFile(path) as z:
            if not any(n.endswith((".iwa", "index.xml", "index.apxl", "index.xml.gz",
                                   "index.apxl.gz", "presentation.apxl")) for n in z.namelist()):
                raise ValueError(hint)
    if progress:
        progress("Converting " + ext + " locally")
    src = dest / ("input" + ext)
    shutil.copyfile(path, src)
    profile = dest / "profile"
    (profile / "user").mkdir(parents=True)
    (profile / "user/registrymodifications.xcu").write_text(
        '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
        '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
        '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>'
        '<prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop>'
        '</item></oor:items>', encoding="utf-8")
    args = [program, "-env:UserInstallation=" + profile.as_uri(), "--headless", "--norestore",
            "--nologo", "--nodefault", "--convert-to", target[1:], "--outdir", str(dest), str(src)]
    try:
        with subprocess.Popen(args, cwd=dest, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as process:
            try:
                for _ in range(120):
                    try:
                        process.wait(timeout=1)
                        break
                    except subprocess.TimeoutExpired:
                        if progress:
                            progress("Converting " + ext + " locally")
                else:
                    raise ValueError("Local conversion timed out. " + hint)
            finally:
                if process.poll() is None:
                    process.kill()
    except OSError as exc:
        raise ValueError(hint) from exc
    output = src.with_suffix(target)
    if process.returncode or not output.is_file():
        raise ValueError(hint)
    return output


def column(number):
    name = ""
    while number:
        number, digit = divmod(number-1, 26)
        name = chr(65 + digit) + name
    return name


def row_blocks(sheet, rows, progress):
    """Keep row context and exact cell coordinates even for sparse sheets."""
    headers = None
    for number, values in rows:
        if progress and number % 1000 == 0:
            progress("Reading worksheet rows", number, 0, "rows")
        cells = [(i, str(v).strip()) for i, v in values if v is not None and str(v).strip()]
        if not cells:
            continue
        # Only the first populated row can supply column names. Later text
        # rows in a headerless table are data, even if all cells are words.
        labels = headers is None and len(cells) > 1 and all(
            not v.startswith("=") and len(v) <= 80 and any(c.isalpha() for c in v)
            for _, v in cells)
        if headers is None:
            headers = dict(cells) if labels else {}
        # Bound groups so a wide row does not disappear from memory selection.
        parts = []
        for i, value in cells:
            key = column(i) + str(number)
            label = "" if labels else headers.get(i, "")
            item = f"{key} {label}={value}" if label else f"{key}={value}"
            if parts and len(" | ".join(parts)) + len(item) > 345:
                yield f"{sheet}!{first}:{last}", " | ".join(parts)
                parts = []
            if not parts:
                first = key
            last = key
            parts.append(item)
        yield f"{sheet}!{first}" + (f":{last}" if first != last else ""), " | ".join(parts)


def sheets(path, progress):
    if path.suffix.lower() == ".xlsx":
        import openpyxl
        book = openpyxl.load_workbook(path, read_only=True, keep_links=False, data_only=False)
        try:
            for i, sheet in enumerate(book.worksheets, 1):
                if progress:
                    progress("Reading workbook", i-1, len(book.worksheets), "sheets")
                # Some exports incorrectly report only A1 as the used range.
                sheet.reset_dimensions()
                rows = ((n, enumerate(vals, 1)) for n, vals in enumerate(sheet.values, 1))
                yield from row_blocks(sheet.title, rows, progress)
                if progress:
                    progress("Reading workbook", i, len(book.worksheets), "sheets")
        finally:
            book.close()
    else:
        import xlrd
        book = xlrd.open_workbook(str(path), on_demand=True)
        try:
            for i in range(book.nsheets):
                if progress:
                    progress("Reading workbook", i, book.nsheets, "sheets")
                sheet = book.sheet_by_index(i)
                def values(row):
                    for j, cell in enumerate(row, 1):
                        if cell.ctype == xlrd.XL_CELL_DATE:
                            yield j, xlrd.xldate_as_datetime(cell.value, book.datemode)
                        elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                            yield j, bool(cell.value)
                        else:
                            yield j, cell.value
                rows = ((n+1, values(sheet.row(n))) for n in range(sheet.nrows))
                yield from row_blocks(sheet.name, rows, progress)
                book.unload_sheet(i)
                if progress:
                    progress("Reading workbook", i+1, book.nsheets, "sheets")
        finally:
            book.release_resources()


def slide_shapes(shapes, location):
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    for i, shape in enumerate(shapes, 1):
        label = f"{location}, shape {i}"
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from slide_shapes(shape.shapes, label)
        elif shape.has_table:
            for j, row in enumerate(shape.table.rows, 1):
                yield f"{label}, row {j}", " | ".join(c.text for c in row.cells)
        elif shape.has_text_frame:
            yield label, shape.text


def slides(path, progress):
    from pptx import Presentation
    deck = Presentation(path)
    for i, slide in enumerate(deck.slides, 1):
        if progress:
            progress("Reading presentation", i-1, len(deck.slides), "slides")
        yield from slide_shapes(slide.shapes, f"slide {i}")
        if slide.has_notes_slide:
            frame = slide.notes_slide.notes_text_frame
            if frame:
                yield f"slide {i}, speaker notes", frame.text
        if progress:
            progress("Reading presentation", i, len(deck.slides), "slides")


def odf(path, progress):
    from defusedxml.ElementTree import fromstring
    ns = "{urn:oasis:names:tc:opendocument:xmlns:"
    text = ns + "text:1.0}"
    draw = ns + "drawing:1.0}"
    table = ns + "table:1.0}"
    office = ns + "office:1.0}"
    pres = ns + "presentation:1.0}"
    with ZipFile(path) as z:
        root = fromstring(z.read("content.xml"), forbid_dtd=True)

    def paragraphs(node):
        for el in node.iter():
            if el.tag in (text+"p", text+"h"):
                yield "".join(el.itertext()).strip()

    def number_repeated(element, key):
        n = int(element.get(table+key, "1"))
        if n < 1 or n > 1048576:
            raise ValueError("Invalid repeated cells or rows in OpenDocument.")
        return n

    def rows(sheet):
        n = 1
        for row in sheet.iter(table+"table-row"):
            repeat = number_repeated(row, "number-rows-repeated")
            values = []
            pos = 1
            for cell in row:
                if cell.tag not in (table+"table-cell", table+"covered-table-cell"):
                    continue
                span = number_repeated(cell, "number-columns-repeated")
                content = " ".join(paragraphs(cell)).strip()
                if not content:
                    content = next((cell.get(office+k) for k in
                                    ("string-value","date-value","value","boolean-value","time-value")
                                    if cell.get(office+k)), "")
                if content:
                    if span > 16384:
                        raise ValueError("Invalid number of repeated spreadsheet cells.")
                    values.extend((i, content) for i in range(pos, pos+span))
                pos += span
            if values:
                for j in range(repeat):
                    yield n+j, values
            n += repeat

    suffix = path.suffix.lower()
    if suffix == ".ods":
        sheets = list(root.iter(table+"table"))
        for i, sheet in enumerate(sheets, 1):
            if progress:
                progress("Reading workbook", i-1, len(sheets), "sheets")
            yield from row_blocks(sheet.get(table+"name") or f"Sheet{i}", rows(sheet), progress)
            if progress:
                progress("Reading workbook", i, len(sheets), "sheets")
    elif suffix == ".odp":
        pages = list(root.iter(draw+"page"))
        for i, page in enumerate(pages, 1):
            for child in page:
                label = f"slide {i}" + (", speaker notes" if child.tag == pres+"notes" else "")
                for para in paragraphs(child):
                    yield label, para
            if progress:
                progress("Reading presentation", i, len(pages), "slides")
    else:
        for i, para in enumerate(paragraphs(root), 1):
            yield f"paragraph {i}", para
