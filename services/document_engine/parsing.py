import hashlib
import io
import re

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_BYTES = 1_500_000
MAX_TEXT = 400_000

OBLIGATION = re.compile(
    r"\b(?:must(?:\s+not)?|shall(?:\s+not)?|is required to|are required to)\b", re.IGNORECASE
)


def requirement_candidates(passages):
    seen = set()
    candidates = []
    for passage in passages:
        for sentence in re.split(r"(?<=[.!?])\s+", passage["content"]):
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


def parse_document(data: bytes, media: str):
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("Document must be between 1 byte and 1.5 MB")
    if media == "application/pdf":
        try:
            reader = PdfReader(io.BytesIO(data), strict=True)
            if reader.is_encrypted or len(reader.pages) > 60:
                raise ValueError("Use an unencrypted PDF with at most 60 pages")
            pages = [(i, page.extract_text() or "") for i, page in enumerate(reader.pages, 1)]
        except (PyPdfError, RecursionError, OverflowError) as exc:
            raise ValueError("Unable to parse PDF") from exc
    else:
        try:
            pages = [(None, data.decode("utf-8"))]
        except UnicodeDecodeError as exc:
            raise ValueError("Text must be UTF-8") from exc
    if sum(len(page) for _, page in pages) > MAX_TEXT:
        raise ValueError("Document contains too much extracted text")
    chunks = []
    for page, content in pages:
        words = re.sub(r"[\x00-\x08\x0e-\x1f]", " ", content).split()
        start = 0
        while start < len(words):
            end = min(len(words), start + 150)
            chunks.append({"page": page, "content": " ".join(words[start:end])})
            if end == len(words):
                break
            start = end - 25
    if not chunks:
        raise ValueError("Document has no extractable text")
    return hashlib.sha256(data).hexdigest(), chunks
