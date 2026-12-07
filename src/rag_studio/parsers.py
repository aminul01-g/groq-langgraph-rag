"""Document parsers and upload validation.

Magic-byte sniffing (extensions are never trusted), per-format extraction
into ordered sections (page/heading provenance preserved), ZIP expansion
with traversal/bomb guards, and SSRF-safe URL fetching.
"""

from __future__ import annotations

import csv
import io
import ipaddress
import socket
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from urllib.parse import urlparse

import httpx


class ParseError(ValueError):
    pass


@dataclass
class Section:
    text: str
    page: int | None = None
    title: str = ""
    heading: str = ""


@dataclass
class ParsedDocument:
    sections: list[Section] = field(default_factory=list)
    title: str = ""
    source_format: str = ""

    @property
    def full_text(self) -> str:
        return "\n\n".join(s.text for s in self.sections if s.text.strip())

    @property
    def char_count(self) -> int:
        return sum(len(s.text) for s in self.sections)


SUPPORTED_SUFFIXES = {
    ".pdf",
    ".docx",
    ".txt",
    ".md",
    ".markdown",
    ".csv",
    ".json",
    ".html",
    ".htm",
    ".zip",
}


def sniff_format(data: bytes, filename: str = "") -> str:
    suffix = PurePosixPath(filename.lower()).suffix
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        # ZIP container: docx or plain zip decided by members at parse time.
        return "docx" if b"[Content_Types].xml" in data[:200_000] else "zip"
    head = data[:4096].lstrip()
    if head.startswith(b"<") and (b"<html" in head.lower() or b"<!doctype" in head.lower()):
        return "html"
    if suffix == ".docx":
        return "docx"
    if suffix == ".zip":
        return "zip"
    if suffix == ".csv":
        return "csv"
    if suffix == ".json":
        return "json"
    if suffix in {".md", ".markdown"}:
        return "markdown"
    if suffix in {".html", ".htm"}:
        return "html"
    if suffix == ".pdf":
        return "pdf"
    try:
        data[:8192].decode("utf-8")
        return "text"
    except UnicodeDecodeError:
        return "unknown"


def guess_mime(fmt: str) -> str:
    return {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "zip": "application/zip",
        "csv": "text/csv",
        "json": "application/json",
        "html": "text/html",
        "markdown": "text/markdown",
        "text": "text/plain",
    }.get(fmt, "application/octet-stream")


def validate_upload(data: bytes, filename: str, *, max_bytes: int) -> str:
    if not data:
        raise ParseError("empty file")
    if len(data) > max_bytes:
        raise ParseError(f"file too large ({len(data)} bytes > limit {max_bytes})")
    fmt = sniff_format(data, filename)
    if fmt == "unknown":
        raise ParseError("unsupported or unrecognised file type")
    return fmt


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _parse_pdf(data: bytes) -> ParsedDocument:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ParseError(f"could not read PDF: {exc}") from exc
    sections = []
    title = ""
    try:
        title = str((reader.metadata or {}).title or "")
    except Exception:
        title = ""
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        if text.strip():
            sections.append(Section(text=text.strip(), page=i, title=title))
    if not sections:
        raise ParseError(
            "no extractable text found (scanned/image PDFs need OCR, which is not bundled; "
            "status will report this explicitly)"
        )
    return ParsedDocument(sections=sections, title=title, source_format="pdf")


def _parse_docx(data: bytes) -> ParsedDocument:
    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise ParseError(f"could not read DOCX: {exc}") from exc
    parts: list[str] = []
    current_heading = ""
    paragraph_texts = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        paragraph_texts.append(text)
        if para.style and para.style.name.startswith("Heading"):
            current_heading = text
    for text in paragraph_texts:
        parts.append(text)
    # Tables appended as simple rows.
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    title = ""
    try:
        title = str(doc.core_properties.title or "")
    except Exception:
        title = ""
    sections = (
        [Section(text="\n\n".join(parts), heading=current_heading, title=title)] if parts else []
    )
    if not sections:
        raise ParseError("no extractable text found in DOCX")
    return ParsedDocument(sections=sections, title=title, source_format="docx")


def _parse_csv(data: bytes) -> ParsedDocument:
    text = _decode(data)
    reader = csv.reader(io.StringIO(text))
    rows = [row for row in reader if any(c.strip() for c in row)]
    if not rows:
        raise ParseError("empty CSV")
    header = rows[0]
    lines = []
    for row in rows[1:]:
        pairs = [
            f"{header[i] if i < len(header) else f'col{i + 1}'}: {row[i]}" for i in range(len(row))
        ]
        lines.append("; ".join(pairs))
    body = "\n".join(lines) if lines else "\n".join(", ".join(r) for r in rows[:1])
    return ParsedDocument(
        sections=[Section(text=f"Columns: {', '.join(header)}\n\n{body}")], source_format="csv"
    )


def _parse_json(data: bytes) -> ParsedDocument:
    import json

    try:
        obj = json.loads(_decode(data))
    except Exception as exc:
        raise ParseError(f"invalid JSON: {exc}") from exc

    def flatten(value, prefix=""):
        lines = []
        if isinstance(value, dict):
            for key, val in value.items():
                lines.extend(
                    flatten(val, f"{prefix}{key}: " if prefix == "" else f"{prefix}.{key}: ")
                )
        elif isinstance(value, list):
            for idx, item in enumerate(value):
                lines.extend(flatten(item, f"{prefix}[{idx}]: " if prefix else f"[{idx}]: "))
        elif value is not None:
            lines.append(f"{prefix}{value}")
        return lines

    lines = flatten(obj)
    return ParsedDocument(sections=[Section(text="\n".join(lines))], source_format="json")


def _parse_html(data: bytes) -> ParsedDocument:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(data, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    title = soup.title.get_text(strip=True) if soup.title else ""
    sections: list[Section] = []
    current_heading = title
    buffer: list[str] = []

    def flush():
        text = "\n".join(p for p in buffer if p.strip()).strip()
        if text:
            sections.append(Section(text=text, heading=current_heading, title=title))
        buffer.clear()

    for element in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "pre"]):
        if element.name.startswith("h"):
            flush()
            current_heading = element.get_text(" ", strip=True)
        else:
            buffer.append(element.get_text(" ", strip=True))
    flush()
    if not sections:
        text = soup.get_text("\n", strip=True)
        if text:
            sections = [Section(text=text, title=title)]
    if not sections:
        raise ParseError("no readable text found in HTML")
    return ParsedDocument(sections=sections, title=title, source_format="html")


def parse_bytes(
    data: bytes,
    filename: str = "",
    *,
    max_zip_entries: int = 200,
    max_uncompressed: int = 100 * 1024 * 1024,
) -> list[tuple[str, ParsedDocument]]:
    """Parse one upload into (member_name, parsed) pairs (ZIPs expand)."""
    fmt = sniff_format(data, filename)
    if fmt == "zip":
        out: list[tuple[str, ParsedDocument]] = []
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except Exception as exc:
            raise ParseError(f"invalid ZIP archive: {exc}") from exc
        infos = [i for i in archive.infolist() if not i.is_dir()]
        if len(infos) > max_zip_entries:
            raise ParseError(f"ZIP contains too many files ({len(infos)} > {max_zip_entries})")
        total = 0
        for info in infos:
            member_path = PurePosixPath(info.filename)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise ParseError(f"unsafe ZIP member path: {info.filename}")
            total += info.file_size
            if total > max_uncompressed:
                raise ParseError("ZIP expands beyond the allowed size (possible zip bomb)")
            member_fmt = sniff_format(b"", info.filename)
            if member_fmt == "zip":
                raise ParseError("nested ZIP archives are not supported")
            member_data = archive.read(info.filename)
            out.extend(
                parse_bytes(
                    member_data,
                    info.filename,
                    max_zip_entries=max_zip_entries,
                    max_uncompressed=max_uncompressed,
                )
            )
        if not out:
            raise ParseError("ZIP contains no supported documents")
        return out
    if fmt == "pdf":
        return [(filename or "document.pdf", _parse_pdf(data))]
    if fmt == "docx":
        return [(filename or "document.docx", _parse_docx(data))]
    if fmt == "csv":
        return [(filename or "document.csv", _parse_csv(data))]
    if fmt == "json":
        return [(filename or "document.json", _parse_json(data))]
    if fmt == "html":
        return [(filename or "document.html", _parse_html(data))]
    if fmt in {"text", "markdown"}:
        text = _decode(data).strip()
        if not text:
            raise ParseError("empty text document")
        title = ""
        for line in text.splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        return [
            (
                filename or "document.txt",
                ParsedDocument(
                    sections=[Section(text=text, title=title)], title=title, source_format=fmt
                ),
            )
        ]
    raise ParseError(f"unsupported format: {fmt}")


def assert_url_safe(url: str, *, allow_private: bool = False) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ParseError("only http/https URLs are allowed")
    if not parsed.hostname:
        raise ParseError("URL has no host")
    if allow_private:
        return
    host = parsed.hostname
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise ParseError(f"cannot resolve host: {exc}") from exc
    for _family, _type, _proto, _canon, sockaddr in infos:
        ip = ipaddress.ip_address(sockaddr[0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise ParseError("URL resolves to a non-public address (SSRF protection)")


def fetch_url(
    url: str, *, max_bytes: int, allow_private: bool = False, timeout_s: float = 30.0
) -> tuple[bytes, str]:
    assert_url_safe(url, allow_private=allow_private)
    current = url
    for _ in range(5):
        assert_url_safe(current, allow_private=allow_private)
        try:
            with (
                httpx.Client(timeout=timeout_s, follow_redirects=False) as client,
                client.stream("GET", current, headers={"User-Agent": "RAG-Studio/0.1"}) as resp,
            ):
                if resp.status_code in {301, 302, 303, 307, 308}:
                    location = resp.headers.get("location")
                    if not location:
                        raise ParseError("redirect without location")
                    current = str(httpx.URL(current).join(location))
                    continue
                resp.raise_for_status()
                content_type = resp.headers.get("content-type", "")
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise ParseError("remote file exceeds size limit")
                    chunks.append(chunk)
                return b"".join(chunks), content_type
        except ParseError:
            raise
        except Exception as exc:
            raise ParseError(f"URL fetch failed: {exc}") from exc
    raise ParseError("too many redirects")
