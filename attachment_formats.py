"""One registry for browser validation, the file chooser, and terminal extraction."""
from pathlib import Path
import re

TEXT = {".txt", ".md", ".markdown", ".rst", ".py", ".sh", ".bash", ".zsh",
        ".ini", ".conf", ".cfg", ".properties", ".service", ".toml",
        ".log", ".log.gz", ".syslog", ".out", ".csv", ".tsv", ".json", ".jsonl", ".ndjson",
        ".xml", ".yaml", ".yml"}
IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
SHEETS = {".xlsx", ".xls"}
OPEN_DOCUMENT = {".odt", ".odp", ".ods"}
CONVERT = {".doc": ".docx", ".ppt": ".pptx", ".pages": ".docx",
           ".numbers": ".xlsx", ".key": ".pptx"}
OTHER = {".html", ".htm", ".eml", ".msg", ".epub", ".rtf", ".pptx"}
FORMATS = tuple(sorted(TEXT | IMAGES | SHEETS | OPEN_DOCUMENT | set(CONVERT)
                       | OTHER | {".pdf", ".docx"}))
# Common extensionless Linux text files and rotated plaintext logs.
_LOG = re.compile(r"(?:syslog|messages|auth\.log|secure|kern\.log|dmesg|daemon\.log|.+\.log)(?:\.\d+)?$")
PLAIN_NAMES = {"hosts", "fstab", "resolv.conf", "os-release", "readme", "dockerfile",
               "makefile", ".bashrc", ".zshrc", ".profile"}


def suffix(name):
    """Canonical suffix for dispatch. Never pass a user-supplied path to the uploader."""
    base = Path(name).name.lower()
    if base.endswith(".gz") and _LOG.fullmatch(base[:-3]):
        return ".log.gz"
    if _LOG.fullmatch(base):
        return ".log"
    if base in PLAIN_NAMES:
        return ".txt"
    return Path(base).suffix
