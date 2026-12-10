"""Turn pasted text or PMC JATS XML into an ``RGDocument`` with stable sentence IDs.

XML hardening follows the pilot policy (``AGENTS.md`` section 9): entity declarations are refused,
no DTD is loaded, network access and entity resolution are off, and huge trees are refused.
Successful parsing never implies safe reuse.
"""

from __future__ import annotations

import hashlib
import re

from lxml import etree  # type: ignore[import-untyped]

from app.rg.schemas import RGDocument, RGSentence

MAX_TEXT_CHARS = 400_000
MAX_XML_BYTES = 4_000_000
MAX_SENTENCES = 10_000

_ABBREVIATIONS = (
    "e.g",
    "i.e",
    "et al",
    "vs",
    "Fig",
    "Figs",
    "No",
    "approx",
    "Dr",
    "Prof",
    "cf",
    "Eq",
    "Ref",
    "Inc",
    "Ltd",
    "St",
    "Mr",
    "Ms",
    "Mrs",
    "Jr",
    "Sr",
    "ca",
    "resp",
    "min",
    "max",
    "Suppl",
)
_ABBREV_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(item) for item in _ABBREVIATIONS) + r")\.$", re.IGNORECASE
)
_BOUNDARY = re.compile(r"(?<=[.!?])[\"')\]]?\s+(?=[\"'(\[]?[A-Z0-9])")
_HEADING = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+)?[A-Z][A-Za-z0-9 ,:/&()'\-]{1,78}$")


class ParseError(ValueError):
    pass


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    pieces: list[str] = []
    start = 0
    for match in _BOUNDARY.finditer(text):
        candidate = text[start : match.start()].strip()
        if _ABBREV_RE.search(candidate) or re.search(r"\b[A-Z]\.$", candidate):
            continue
        if candidate:
            pieces.append(candidate)
        start = match.end()
    tail = text[start:].strip()
    if tail:
        pieces.append(tail)
    return pieces


def _doc_id(prefix: str, payload: str) -> str:
    return f"{prefix}-{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:12]}"


def _is_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 80 or stripped.endswith((".", ",", ";")):
        return False
    words = stripped.split()
    return len(words) <= 10 and bool(_HEADING.match(stripped))


def parse_text(
    text: str, pair_id: str, doc_type: str = "uploaded", doc_id: str | None = None
) -> RGDocument:
    if len(text) > MAX_TEXT_CHARS:
        raise ParseError("text too long")
    section: str | None = None
    sentences: list[RGSentence] = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = [line for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        if _is_heading(lines[0]):
            section = lines[0].strip()
            lines = lines[1:]
        for sentence in split_sentences(" ".join(lines)):
            sentences.append(
                RGSentence(sid=f"s{len(sentences) + 1:04d}", section=section, text=sentence)
            )
            if len(sentences) > MAX_SENTENCES:
                raise ParseError("too many sentences")
    if not sentences:
        raise ParseError("no sentences found")
    return RGDocument(
        doc_id=doc_id or _doc_id("upload", text),
        pair_id=pair_id,
        doc_type=doc_type,
        source={"dataset": "user-upload"},
        sentences=sentences,
    )


_SKIP_TAGS = {"ref-list", "fn-group", "table", "disp-formula", "inline-formula", "ack", "glossary"}


def _local(tag: object) -> str:
    return tag.split("}")[-1] if isinstance(tag, str) else ""


def parse_jats(
    xml: str | bytes, pair_id: str, doc_type: str = "uploaded", doc_id: str | None = None
) -> RGDocument:
    raw = xml.encode("utf-8") if isinstance(xml, str) else xml
    if len(raw) > MAX_XML_BYTES:
        raise ParseError("XML too large")
    # Decode before checking, so UTF-16 input cannot hide an entity declaration.
    try:
        decoded = (
            raw.decode("utf-8")
            if not raw.startswith((b"\xff\xfe", b"\xfe\xff"))
            else raw.decode("utf-16")
        )
    except UnicodeDecodeError as error:
        raise ParseError("XML is not valid UTF-8 or UTF-16") from error
    if re.search(r"<!ENTITY", decoded, re.IGNORECASE):
        raise ParseError("XML entity declarations are not allowed")
    decoded = re.sub(r"<\?xml[^>]*\?>", "", decoded, count=1)
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        huge_tree=False,
        remove_comments=True,
        remove_pis=True,
    )
    try:
        root = etree.fromstring(decoded.encode("utf-8"), parser=parser)
    except etree.XMLSyntaxError as error:
        raise ParseError("XML is not well-formed") from error

    sentences: list[RGSentence] = []

    def add(text: str, section: str | None) -> None:
        for sentence in split_sentences(text):
            if len(sentences) >= MAX_SENTENCES:
                raise ParseError("too many sentences")
            sentences.append(
                RGSentence(sid=f"s{len(sentences) + 1:04d}", section=section, text=sentence)
            )

    title_el = next((el for el in root.iter() if _local(el.tag) == "article-title"), None)
    title = " ".join("".join(title_el.itertext()).split()) if title_el is not None else None
    if title:
        add(title, "Title")

    def walk(element: etree._Element, section: str | None) -> None:
        name = _local(element.tag)
        if name in _SKIP_TAGS:
            return
        if name == "sec":
            heading = next((child for child in element if _local(child.tag) == "title"), None)
            if heading is not None:
                section = " ".join("".join(heading.itertext()).split()) or section
        if name in {"p", "caption"}:
            add("".join(element.itertext()), section)
            return
        for child in element:
            walk(child, section)

    for container in root.iter():
        if _local(container.tag) == "abstract":
            walk(container, "Abstract")
            break
    body = next((el for el in root.iter() if _local(el.tag) == "body"), None)
    if body is not None:
        walk(body, None)
    if not sentences:
        raise ParseError("no text found in JATS body or abstract")
    return RGDocument(
        doc_id=doc_id or _doc_id("jats", decoded),
        pair_id=pair_id,
        doc_type=doc_type,
        title=title,
        source={"dataset": "user-upload", "format": "jats"},
        sentences=sentences,
    )
