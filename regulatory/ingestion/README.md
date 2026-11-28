# Regulatory ingestion and retrieval

> **FinShield AI is an independent open-source reference implementation. It is not affiliated with, endorsed by, or operated by the Reserve Bank of India (RBI), the Government of India, or any financial institution. The project uses synthetic/demo data and publicly available information for research, education, and engineering purposes.**

Provide a title, publisher, publication date, source HTTPS URL, and text or text PDF. Public circulars, master directions, notifications, and security guidance can be indexed when reuse is permitted. The system reads uploaded content and stores the source URL as citation metadata. It does not retrieve remote URLs. The bundled document is synthetic.

The parser caps uploads at 1.5 MB and PDFs at 60 pages. It extracts text separately per PDF page and creates chunks of 150 words with a 25-word overlap. Documents are deduplicated per organization by SHA-256. Scanned documents require external OCR. Retrieval combines a 384-dimensional hashed term vector and lexical overlap. The indexed text is quoted with passage and page citations. The application responds with **Insufficient evidence in indexed sources.** when retrieval finds no suitable passages.

An optional OpenAI-compatible provider can rerank shortlisted passages when explicitly requested through the API. It receives the query and matching passage excerpts. Its reply is restricted to validated source indices. Use only authorized public or synthetic content with the provider. In the document library, **Read passages** also exposes source sentences containing obligation language. Analysts can save these as structured drafts, approve them, and map them to technical controls.
