import hashlib
import io
import re
from collections import deque
from dataclasses import dataclass
from html.parser import HTMLParser
from unicodedata import normalize

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_BYTES = 1_500_000
MAX_TEXT = 400_000
CHUNK_WORDS = 150
OVERLAP_WORDS = 25
OBLIGATION = re.compile(
    r"\b(?:must(?:\s+not)?|shall(?:\s+not)?|is required to|are required to)\b", re.IGNORECASE
)
ABBREVIATION = re.compile(
    r"(?:\b(?:no|nos|dr|mr|ms|mrs|ltd|co|e\.g|i\.e|u\.s|r\.b\.i)\.|\b[A-Z]\.)$", re.I
)
BLOCK_TAGS = frozenset(
    {"article", "section", "main", "div", "p", "li", "tr", "td", "th", "h1", "h2", "h3", "br"}
)
SKIP_TAGS = frozenset({"script", "style", "noscript", "template", "svg", "nav", "footer", "iframe"})


@dataclass(frozen=True)
class ParsedDocument:
    digest: str
    passages: list[dict]
    header: str
    metadata: dict[str, str]


class PublicHtml(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.title = []
        self.heading = []
        self.metadata = {}
        self.in_head = False
        self.in_title = False
        self.in_heading = False
        self.skipped = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in SKIP_TAGS:
            self.skipped.append(tag)
        if self.skipped:
            return
        if tag == "head":
            self.in_head = True
        elif tag == "title":
            self.in_title = True
        elif tag == "h1" and not self.heading:
            self.in_heading = True
        elif tag == "meta" and self.in_head:
            key = (values.get("property") or values.get("name") or "").casefold()
            if key in {
                "og:title",
                "dc.title",
                "dc.publisher",
                "dc.date.issued",
                "article:published_time",
            } and values.get("content"):
                self.metadata.setdefault(key, values["content"])
        if tag in BLOCK_TAGS:
            self.parts.append("\n\n")

    def handle_endtag(self, tag):
        if self.skipped:
            if tag == self.skipped[-1]:
                self.skipped.pop()
            return
        if tag == "head":
            self.in_head = False
        elif tag == "title":
            self.in_title = False
        elif tag == "h1":
            self.in_heading = False
        if tag in BLOCK_TAGS:
            self.parts.append("\n\n")

    def handle_data(self, data):
        if self.skipped:
            return
        if self.in_title:
            self.title.append(data)
        elif not self.in_head:
            self.parts.append(data)
            if self.in_heading:
                self.heading.append(data)


def clean_text(text):
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b\ufeff]", "", normalize("NFC", text))
    return " ".join(text.split())


def sentences(text):
    start = 0
    for whitespace in re.finditer(r"\n\n|(?<=[.!?])\s+", text):
        end = whitespace.start()
        if "\n\n" not in whitespace[0] and ABBREVIATION.search(text[max(start, end - 12) : end]):
            continue
        yield text[start:end]
        start = whitespace.end()
    if start < len(text):
        yield text[start:]


def page_chunks(content):
    window = deque()
    count = 0
    for sentence in sentences(content):
        words = sentence.split()
        size = len(words)
        if size > CHUNK_WORDS:
            if window:
                yield "\n\n".join(text for text, _ in window)
                window.clear()
                count = 0
            for start in range(0, size, CHUNK_WORDS - OVERLAP_WORDS):
                end = start + CHUNK_WORDS
                yield " ".join(words[start:end])
                if end >= size:
                    break
            continue
        if count + size > CHUNK_WORDS:
            yield "\n\n".join(text for text, _ in window)
            while count > min(OVERLAP_WORDS, CHUNK_WORDS - size):
                count -= window.popleft()[1]
        window.append((sentence, size))
        count += size
    if window:
        yield "\n\n".join(text for text, _ in window)


def requirement_candidates(passages):
    seen = set()
    candidates = []
    for passage in passages:
        for sentence in sentences(passage["content"]):
            if (
                sentence not in seen
                and 18 <= len(sentence) <= 600
                and sentence.endswith((".", "!", "?"))
                and OBLIGATION.search(sentence)
            ):
                seen.add(sentence)
                candidates.append(
                    {
                        "chunk_id": passage["id"],
                        "position": passage["position"],
                        "page": passage["page"],
                        "statement": sentence,
                    }
                )
                if len(candidates) == 50:
                    return candidates
    return candidates


def read_document(data: bytes, media: str):
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("Document must be between 1 byte and 1.5 MB")
    metadata = {}
    if media == "application/pdf":
        try:
            reader = PdfReader(io.BytesIO(data), strict=True)
            if reader.is_encrypted or len(reader.pages) > 60:
                raise ValueError("Use an unencrypted PDF with at most 60 pages")
            if reader.metadata and reader.metadata.title:
                metadata["title"] = str(reader.metadata.title)
            pages = (
                (index, page.extract_text() or "") for index, page in enumerate(reader.pages, 1)
            )
            passages, header = extract_chunks(pages)
        except (PyPdfError, RecursionError, OverflowError, TypeError) as exc:
            raise ValueError("Unable to parse PDF") from exc
    elif media in {"text/plain", "text/html"}:
        try:
            content = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("Text and HTML must be UTF-8") from exc
        if media == "text/html":
            parser = PublicHtml()
            parser.feed(content)
            parser.close()
            tags = parser.metadata
            metadata = {
                "title": tags.get("dc.title")
                or tags.get("og:title")
                or "".join(parser.heading)
                or "".join(parser.title),
                "publisher": tags.get("dc.publisher", ""),
                "published_on": tags.get("dc.date.issued")
                or tags.get("article:published_time", ""),
            }
            content = "".join(parser.parts)
        passages, header = extract_chunks([(None, content)])
    else:
        raise ValueError("Use a text PDF, UTF-8 text, or UTF-8 HTML document")
    return ParsedDocument(hashlib.sha256(data).hexdigest(), passages, header, metadata)


def extract_chunks(pages):
    size = 0
    chunks = []
    header = ""
    for page, text in pages:
        size += len(text)
        if size > MAX_TEXT:
            raise ValueError("Document contains too much extracted text")
        if not header and text.strip():
            header = text[:4_000]
        paragraphs = (clean_text(part) for part in re.split(r"(?:\r?\n)[ \t]*(?:\r?\n)+", text))
        cleaned = "\n\n".join(part for part in paragraphs if part)
        chunks.extend({"page": page, "content": content} for content in page_chunks(cleaned))
    if not chunks:
        raise ValueError("Document has no extractable text")
    return chunks, header


def parse_document(data: bytes, media: str):
    parsed = read_document(data, media)
    return parsed.digest, parsed.passages
