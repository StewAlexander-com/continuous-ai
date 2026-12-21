"""Text-only extraction for single-file iWork archives, with no app automation."""
from pathlib import PurePosixPath
from zipfile import ZipFile

from office_readers import row_blocks


def modern(path):
    with ZipFile(path) as archive:
        return "Index/Document.iwa" in archive.namelist()


def numbers(path, progress):
    from numbers_parser import Document
    if progress:
        progress("Opening Numbers workbook")
    book = Document(path)
    # The pinned numbers-parser loads all objects eagerly but keeps the ZIP
    # in a reference cycle and has no public close(). Release the upload
    # before yielding any rows so Windows can remove it even on cancellation.
    book._model.objects._iwork._zipf.close()
    for i, sheet in enumerate(book.sheets, 1):
        for table in sheet.tables:
            rows = ((j, enumerate(row, 1)) for j, row in enumerate(table.rows(values_only=True), 1))
            yield from row_blocks(f"{sheet.name}, {table.name}", rows, progress)
        if progress:
            progress("Reading Numbers workbook", i, len(book.sheets), "sheets")


def _messages(raw):
    """Read IWA message framing. Decode only shared word-processing text objects."""
    from google.protobuf.internal.decoder import _DecodeVarint32
    from numbers_parser.generated.TSPArchiveMessages_pb2 import ArchiveInfo
    from numbers_parser.generated.TSWPArchives_pb2 import StorageArchive

    offset = 0
    while offset < len(raw):
        length, start = _DecodeVarint32(raw, offset)
        offset = start + length
        if not length or offset > len(raw):
            raise ValueError("Invalid iWork message header.")
        header = ArchiveInfo.FromString(raw[start:offset])
        for info in header.message_infos:
            start = offset
            offset += info.length
            if offset > len(raw):
                raise ValueError("Incomplete iWork message.")
            if info.type not in (2001, 2005):
                continue
            item = StorageArchive.FromString(raw[start:offset])
            if item.HasField("in_document") and not item.in_document:
                continue
            if item.kind in (item.BODY, item.TEXTBOX, item.FOOTNOTE, item.NOTE, item.CELL):
                for text in item.text:
                    yield header.identifier, text.replace("\ufffc", " ")


def text_objects(path, progress):
    """Use internal file and object IDs. A slide ID is not a slide number."""
    from cramjam import snappy
    budget = 128 * 1024**2
    with ZipFile(path) as archive:
        members = [n for n in archive.namelist() if n.startswith("Index/")
                   and n.endswith(".iwa") and PurePosixPath(n).stem.split("-")[0]
                   in ("Document", "Slide", "Section", "TextStorage", "BodyText", "Text")]
        for i, member in enumerate(members, 1):
            if progress:
                progress("Reading iWork text", i-1, len(members), "sections")
            raw = bytearray()
            with archive.open(member) as stream:
                while header := stream.read(4):
                    if len(header) != 4 or header[0] != 0:
                        raise ValueError("Unsupported iWork compression.")
                    chunk = stream.read(int.from_bytes(header[1:], "little"))
                    budget -= snappy.decompress_raw_len(chunk)
                    if budget < 0:
                        raise ValueError("Expanded iWork text exceeds the reader limit.")
                    raw.extend(bytes(snappy.decompress_raw(chunk)))
            for ident, text in _messages(bytes(raw)):
                yield f"{PurePosixPath(member).stem}, text object {ident}", text
            if progress:
                progress("Reading iWork text", i, len(members), "sections")
