import re
from datetime import date, datetime
from urllib.parse import urlsplit

from apps.api.regulatory_schema_v1 import DocumentKind
from services.document_engine.parsing import clean_text

RBI_REFERENCE = re.compile(r"\bRBI/\d{4}-\d{2}/\d{1,6}\b", re.I)
RBI_KINDS = {
    DocumentKind.RBI_CIRCULAR,
    DocumentKind.RBI_NOTIFICATION,
    DocumentKind.RBI_MASTER_DIRECTION,
}


def header_field(header, labels):
    match = re.search(rf"^(?:{labels})\s*:\s*([^\r\n]+)", header, flags=re.I | re.M)
    return clean_text(match[1]) if match else ""


def publication_date(value):
    value = clean_text(value)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T[^ ]+)?", value):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    value = re.sub(r"\b(\d{1,2})(st|nd|rd|th)\b", r"\1", value, flags=re.I)
    for pattern in ("%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    return None


def classify(title, official_rbi):
    if official_rbi:
        for phrase, kind in (
            (r"\bmaster directions?\b", DocumentKind.RBI_MASTER_DIRECTION),
            (r"\bnotification\b", DocumentKind.RBI_NOTIFICATION),
            (r"\bcircular\b", DocumentKind.RBI_CIRCULAR),
        ):
            if re.search(phrase, title, flags=re.I):
                return kind
    return (
        DocumentKind.PUBLIC_CYBERSECURITY_GUIDANCE
        if re.search(r"\b(cybersecurity|cyber security|cyber resilience)\b", title, re.I)
        else DocumentKind.PUBLIC_REGULATORY_GUIDANCE
    )


def source_metadata(
    parsed,
    *,
    source_url,
    synthetic,
    title=None,
    publisher=None,
    published_on=None,
    document_kind=None,
    document_number=None,
):
    host = (urlsplit(source_url).hostname or "").lower()
    official_rbi = host == "rbi.org.in" or host.endswith(".rbi.org.in")
    header = parsed.header
    title = clean_text(
        title or header_field(header, "title|document title") or parsed.metadata.get("title", "")
    )
    publisher = clean_text(
        publisher
        or header_field(header, "publisher|published by|issued by")
        or parsed.metadata.get("publisher", "")
    )
    if (
        not publisher
        and official_rbi
        and re.search(r"\bReserve Bank of India\b", header, flags=re.I)
    ):
        publisher = "Reserve Bank of India"
    raw_date = header_field(
        header, "publication date|published on|issued on|date of issue|date"
    ) or parsed.metadata.get("published_on", "")
    published_on = published_on or publication_date(raw_date)
    if not 3 <= len(title) <= 200 or not 3 <= len(publisher) <= 120 or published_on is None:
        raise ValueError(
            "Provide a title, publisher, and publication date when the document metadata is missing or invalid"
        )

    kind = document_kind or (DocumentKind.SYNTHETIC if synthetic else classify(title, official_rbi))
    if (kind == DocumentKind.SYNTHETIC) != synthetic:
        raise ValueError("Synthetic classification must match the document's synthetic flag")
    if kind in RBI_KINDS and not official_rbi:
        raise ValueError("RBI document categories require an RBI source URL under rbi.org.in")
    match = RBI_REFERENCE.search(header) if official_rbi else None
    number = clean_text(
        document_number
        or header_field(header, "document (?:number|no\\.)|reference(?: number)?")
        or (match[0] if match else "")
    )
    if len(number) > 120:
        raise ValueError("Document number must contain at most 120 characters")
    return (
        {
            "title": title,
            "publisher": publisher,
            "published_on": published_on,
            "source_url": source_url,
            "synthetic": synthetic,
        },
        {"document_kind": kind, "document_number": number or None},
    )
