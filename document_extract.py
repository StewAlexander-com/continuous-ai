"""Shared adapter for location-labelled document readers."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import logging

import attachment_formats as formats
from document_memory import Source
import iwork_reader
import office_readers as office
import publication_readers as publication

# A small upload can describe a much larger archive or repeated spreadsheet.
# Stop explicitly on such input, never return a silently truncated document.
MAX_UNPACKED = 256 * 1024**2
MAX_EXTRACTED = 100 * 1024**2


def check_archive(path):
    with ZipFile(path) as z:
        members = z.infolist()
        if len(members) > 20000 or sum(i.file_size for i in members) > MAX_UNPACKED:
            raise ValueError("Document expands beyond the local reader limit. Split it into smaller files.")
        if any(i.flag_bits & 1 for i in members):
            raise ValueError("Encrypted documents must be unlocked before review.")


def reader(path, ext, progress, dates=None):
    if ext == ".numbers":
        return iwork_reader.numbers(path, progress), "Numbers cell values. Formulas are not recalculated."
    if ext in (".pages", ".key"):
        return iwork_reader.text_objects(path, progress), (
            "Partial iWork text only. Object IDs indicate the source. Order, tables, "
            "notes and visual content may be incomplete.")
    if ext in formats.SHEETS:
        return office.sheets(path, progress), ("Formulas shown as text." if ext == ".xlsx" else
                                              "Legacy workbook values may be cached.")
    if ext == ".pptx":
        return office.slides(path, progress), "Slide text, tables and speaker notes. Visuals excluded."
    if ext in formats.OPEN_DOCUMENT:
        return office.odf(path, progress), "OpenDocument text and tables. Visuals excluded."
    if ext in formats.IMAGES:
        return publication.image_text(path, progress), "OCR text only. Diagrams and charts are not interpreted."
    if ext in (".html", ".htm"):
        return publication.html_paragraphs(path.read_bytes(), dates=dates), "Local HTML text only. Linked content excluded."
    if ext == ".epub":
        return publication.epub(path, progress), "EPUB reading order. Images excluded."
    if ext in (".eml", ".msg"):
        return publication.mail(path), "Email body and selected headers. Attachments excluded."
    if ext == ".rtf":
        text = publication.rich_text(path.read_bytes())
        return publication.lines(text, "RTF"), "RTF text only."
    raise ValueError("No reader available for this format.")


def extract(path, progress, config):
    ext = path.suffix.lower()
    modern = False
    if ext in (".numbers", ".pages", ".key"):
        check_archive(path)
        modern = iwork_reader.modern(path)
    if ext in formats.CONVERT and not modern:
        with TemporaryDirectory(prefix="aida-convert-") as directory:
            output = office.convert(path, Path(directory), progress)
            if output.suffix == ".docx":
                check_archive(output)
                import docxreader
                sources = []
                opts = docxreader.docx_options_from_config(config) if isinstance(config, dict) else None
                ok, message, _ = docxreader.extract_docx(output, opts=opts, sources=sources, progress=progress)
                if not ok:
                    raise ValueError(message)
                source = sources[0]
            else:
                source = extract(output, progress, config)
            return replace(source, name=path.name,
                           notice=("Converted locally with LibreOffice. Some formatting or objects "
                                   "may be lost. " + source.notice).strip())
    if ext in {".xlsx", ".pptx", ".epub"} | formats.OPEN_DOCUMENT:
        check_archive(path)
    if progress:
        progress("Reading " + ext[1:].upper() + " text")
    dates = []
    rows, notice = reader(path, ext, progress, dates)
    blocks = []
    size = 0
    missing = 0
    for i, (location, text) in enumerate(rows, 1):
        if progress and i % 1000 == 0:
            progress("Extracting document text", i, 0, "blocks")
        if not text or not text.strip():
            if ext in formats.IMAGES:
                missing += 1
            continue
        location = " ".join(location.split())
        size += len(location) + len(text) + 5
        if size > MAX_EXTRACTED or len(blocks) >= 1_000_000:
            raise ValueError("Expanded document is too large. Split it into smaller files.")
        blocks.append((location, text.strip()))
    if not blocks or all(loc.startswith("header ") for loc, _ in blocks):
        raise ValueError("No readable text found in this " + ext + " file.")
    if missing:
        notice += f" {missing} frame(s) without recognizable text."
    return Source(path.name, blocks=tuple(blocks), partial=bool(missing) or ext in (".pages", ".key"),
                  ocr=ext in formats.IMAGES, notice=notice, date_metadata=tuple(dates))


def load(path, sources, progress, config):
    from document_review import Cancelled
    try:
        source = extract(path, progress, config)
        text = "\n".join(f"{where} — {value}" for where, value in source.blocks)
        if sources is not None:
            sources.append(source)
        return True, path.name, source.notice + "\n" + text
    except Cancelled:
        raise
    except ImportError as exc:
        return False, f"Missing reader dependency {exc.name}. Re-run Aida setup.", ""
    except ValueError as exc:
        return False, str(exc)[:300] or "Invalid document.", ""
    except Exception as exc:
        logging.getLogger(__name__).warning("Document extraction failed (%s)", type(exc).__name__)
        return False, f"Could not read {path.suffix} text. Check the format, encryption and file integrity.", ""
