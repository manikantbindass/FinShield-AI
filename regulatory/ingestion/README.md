# Regulatory ingestion and retrieval

> **FinShield AI is an independent open-source reference implementation. It is not affiliated with, endorsed by, or operated by the Reserve Bank of India, the Government of India, or any financial institution. The project uses synthetic and public information for research, education, and engineering.**

## Index a source

In **Regulatory Intelligence**, open **Index a document** and provide the publisher's HTTPS source URL and a local UTF-8 text file, UTF-8 HTML file, or text PDF. The categories cover RBI circulars, RBI notifications, RBI master directions, public regulatory guidance, and public cybersecurity guidance. Choose **Synthetic** for fixtures. RBI categories require an `rbi.org.in` source URL. [RBI notifications and circulars](https://www.rbi.org.in/Scripts/NotificationUser.aspx) · [RBI master directions](https://www.rbi.org.in/Scripts/BS_ViewMasterDirections.aspx)

The parser extracts visible HTML text or text from individual PDF pages. It removes skipped HTML elements and normalizes whitespace while retaining paragraph boundaries. Clear text headers and HTML metadata can supply the title, publisher, issue date, and document number. PDF title metadata may supply the title. Enter overrides when the fields are missing or ambiguous. The publication date represents the publisher's stated issue date. A PDF creation timestamp has its own meaning and is excluded from publication-date extraction.

The upload limit is 1.5 MB and the PDF limit is 60 pages. Image-only pages require a text layer in the uploaded document. Passages aim for 150 words and overlap by up to 25 words where possible. PDFs retain their original page numbers. FinShield hashes the uploaded bytes, stores the document and passages under the organization, and embeds the passages using 384-dimensional hashed terms. PostgreSQL uses pgvector cosine search. The source URL is stored as an uploader-supplied citation for the uploaded bytes. [pgvector](https://github.com/pgvector/pgvector)

## Search and cite evidence

Ask a specific question in English. You can narrow the search by document category. Vector retrieval shortlists passages in the signed-in organization. To use an excerpt, FinShield requires support for the question's substantive terms in the same clause. Requested numeric durations or percentages must match, and questions about obligations require obligation language. Questions that depend on current legal status use the abstention response because these records represent indexed editions.

A successful answer quotes indexed text and supplies numbered references with the title, publisher, issue date, source URL, passage, and PDF page when available. The API also returns the document ID, category, document number when known, and SHA-256. The source library can open the original indexed passage and show obligation excerpts for analyst review. If evidence is insufficient, the response is exactly **Insufficient evidence in indexed sources.**

Optional model reranking uses the existing OpenAI-compatible `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` settings. An authorized request to `POST /v1/regulatory/query` can set `use_provider` to `true`. The provider receives only the question and already eligible excerpts. It can select up to three citations or abstain. FinShield validates the selection and renders the excerpts locally. Connection errors and malformed selections use the local ordering. Use authorized public or synthetic content with the provider.

`POST /v1/regulatory/documents` accepts `source_url`, `media`, `content_base64`, and `synthetic`, with optional bibliographic fields and `document_kind`. `POST /v1/regulatory/query` requires `question` and accepts `document_kind`, `regulation_id`, and `use_provider`. Migration `0004` adds classifications for new uploads and preserves existing document IDs and passage citations.
