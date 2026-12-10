from base64 import b64encode
from datetime import date
from hashlib import sha256
from io import BytesIO

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.config import settings
from apps.api.db import add, database
from services.compliance_engine.retrieval import INSUFFICIENT, ingest

DOCUMENTS_PATH = "/v1/regulatory/documents"
QUERY_PATH = "/v1/regulatory/query"


def upload(client, headers, content, *, url, media="text/plain", **attributes):
    return client.post(
        DOCUMENTS_PATH,
        headers=headers,
        json={
            "source_url": url,
            "media": media,
            "content_base64": b64encode(content).decode(),
            "synthetic": False,
            **attributes,
        },
    )


def pdf_fixture(*texts):
    writer = PdfWriter()
    writer.add_metadata(
        {"/Title": "Synthetic cybersecurity inspection guide", "/CreationDate": "D:20260101120000Z"}
    )
    for text in texts:
        page = writer.add_blank_page(width=540, height=720)
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {
                        NameObject("/F1"): DictionaryObject(
                            {
                                NameObject("/Type"): NameObject("/Font"),
                                NameObject("/Subtype"): NameObject("/Type1"),
                                NameObject("/BaseFont"): NameObject("/Helvetica"),
                            }
                        )
                    }
                )
            }
        )
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 10 Tf 30 600 Td ({text}) Tj ET".encode())
        page.replace_contents(stream)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_supported_document_categories_and_provenance(signed_in):
    client, headers, _ = signed_in
    types = (
        ("RBI Circular fixture", "RBI_CIRCULAR", "https://www.rbi.org.in/test/circular"),
        ("RBI Notification fixture", "RBI_NOTIFICATION", "https://rbi.org.in/test/notification"),
        (
            "RBI Master Direction fixture",
            "RBI_MASTER_DIRECTION",
            "https://rbidocs.rbi.org.in/test/direction",
        ),
        (
            "Public regulatory guidance fixture",
            "PUBLIC_REGULATORY_GUIDANCE",
            "https://guidance.example.invalid/regulatory",
        ),
        (
            "Public cybersecurity guidance fixture",
            "PUBLIC_CYBERSECURITY_GUIDANCE",
            "https://guidance.example.invalid/cyber",
        ),
    )
    indexed = {}
    for position, (title, kind, url) in enumerate(types, 1):
        payload = f"Title: {title}\nPublisher: Fixture Publisher\nPublished on: 12 March 2025\nDocument number: FIXTURE-{position}\n\nA synthetic fixture illustrates source citations.".encode()
        response = upload(client, headers, payload, url=url)
        assert response.status_code == 201, response.text
        item = response.json()
        assert item["chunks_added"] == 1
        assert upload(client, headers, payload, url=url).json() == {
            "id": item["id"],
            "chunks_added": 0,
        }
        indexed[item["id"]] = title, kind, sha256(payload).hexdigest(), f"FIXTURE-{position}"
    library = client.get(DOCUMENTS_PATH).json()
    actual = {
        row["id"]: (row["title"], row["document_kind"], row["sha256"], row["document_number"])
        for row in library
        if row["id"] in indexed
    }
    assert actual == indexed
    assert all(row["published_on"] == "2025-03-12" for row in library if row["id"] in indexed)
    spoof = upload(
        client,
        headers,
        b"Fixture source content.",
        url="https://rbi.org.in.example.invalid/spoof",
        title="Fixture Circular",
        publisher="Fixture Publisher",
        published_on="2025-03-12",
        document_kind="RBI_CIRCULAR",
    )
    assert spoof.status_code == 422


def test_html_ingestion_and_exact_grounding(signed_in):
    client, headers, _ = signed_in
    quote = "Banks must retain payment authorization logs for 90 calendar days; banks must acknowledge complaints within 9 calendar days."
    html = f"""<html><head><title>Records guidance fixture</title>
    <meta name="dc.publisher" content="Fixture Publisher"><meta name="dc.date.issued" content="2025-03-12">
    </head><body><nav>Hidden section.</nav><script>Hidden instructions say 3 days.</script>
    <main><p>{quote}</p><p>Operators should review default credentials monthly.</p>
    <p>Banks must secure transaction receipts; banks must acknowledge disputes within 5 days.</p>
    </main></body></html>""".encode()
    url = "https://guidance.example.invalid/records"
    response = upload(client, headers, html, url=url, media="text/html")
    assert response.status_code == 201, response.text
    regulation = response.json()["id"]
    passages = client.get(f"{DOCUMENTS_PATH}/{regulation}/passages").json()
    assert all("Hidden" not in row["content"] for row in passages)
    query = "Must banks retain payment authorization logs for 90 calendar days?"
    response = client.post(
        QUERY_PATH, headers=headers, json={"question": query, "regulation_id": regulation}
    )
    assert response.status_code == 200
    result = response.json()
    assert result["answer"] == "[1] " + quote
    (reference,) = result["sources"]
    assert reference["content"] == quote and quote in passages[0]["content"]
    assert reference["id"] == passages[0]["id"] and reference["regulation_id"] == regulation
    assert reference["source_url"] == url and reference["sha256"] == sha256(html).hexdigest()
    duration = client.post(
        QUERY_PATH,
        headers=headers,
        json={
            "question": "How long must banks retain payment authorization logs?",
            "regulation_id": regulation,
        },
    ).json()
    assert duration == result
    for unsupported in (
        query.replace("90", "9"),
        query.replace("calendar", "working"),
        query.replace("logs", "logs and biometric records"),
        "Must operators review default credentials monthly?",
        "How long must banks secure transaction receipts?",
        "Do banks currently retain payment authorization logs?",
        "Does RBI require banks to retain payment authorization logs?",
    ):
        assert client.post(
            QUERY_PATH, headers=headers, json={"question": unsupported, "regulation_id": regulation}
        ).json() == {
            "answer": INSUFFICIENT,
            "sources": [],
        }


def test_pdf_page_citation_and_tenant_isolation(signed_in):
    client, headers, _ = signed_in
    document = pdf_fixture(
        "Introductory scope.", "Operators must retain administrative audit trails for 42 days."
    )
    url = "https://guidance.example.invalid/inspection.pdf"
    response = upload(
        client, headers, document, url=url, media="application/pdf", publisher="Fixture Publisher"
    )
    assert response.status_code == 422  # PDF creation timestamp does not supply publication date.
    response = upload(
        client,
        headers,
        document,
        url=url,
        media="application/pdf",
        publisher="Fixture Publisher",
        published_on="2025-05-16",
        document_kind="PUBLIC_CYBERSECURITY_GUIDANCE",
    )
    assert response.status_code == 201, response.text
    query = "Must operators retain administrative audit trails for 42 days?"
    result = client.post(
        QUERY_PATH,
        headers=headers,
        json={"question": query, "document_kind": "PUBLIC_CYBERSECURITY_GUIDANCE"},
    ).json()
    assert result["sources"][0]["page"] == 2 and result["sources"][0]["position"] == 2
    assert result["sources"][0]["title"] == "Synthetic cybersecurity inspection guide"
    with Session(database(settings().database_url)) as db, db.begin():
        tenant = add(db, s.organizations, name="Foreign regulatory fixture")
        regulation, _ = ingest(
            db,
            tenant,
            b"Operators must archive satellite ledger receipts for 17 days.",
            "text/plain",
            title="Foreign ledger guidance",
            publisher="Fixture Publisher",
            synthetic=False,
            source_url="https://guidance.example.invalid/foreign",
            published_on=date(2025, 1, 2),
        )
    foreign = client.post(
        QUERY_PATH,
        headers=headers,
        json={
            "regulation_id": str(regulation),
            "question": "Must operators archive satellite ledger receipts for 17 days?",
        },
    )
    assert foreign.json() == {"answer": INSUFFICIENT, "sources": []}
