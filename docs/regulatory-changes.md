# Regulatory change detection

Every regulatory upload runs an edition comparison after indexing. Open **Regulatory Intelligence → Regulatory changes** to view the impact report. It records the edition references, verbatim before and after excerpts, passage and PDF page numbers, severity, affected requirements, mapped controls, linked systems, and recommended review actions.

## Select the edition

Automatic matching looks within the current organization for an earlier edition with the same publisher, document category, and synthetic status. It prefers a matching document number. It can use an exact title when a document number is missing and recognizes older unclassified documents. If the latest candidates are tied, the report records an ambiguous baseline.

Select **Previous edition (optional)** for an amendment with a changed title or document number, or for a same-day edition. An explicit predecessor must belong to the workspace, have the same synthetic status, and be dated no later than the current upload. To resolve a baseline recorded without a comparison, re-upload the same file with an explicit, strictly earlier predecessor. The API preserves an existing comparison and returns the original document ID on duplicate uploads.

## Read the report

The engine compares normalized indexed text, collapses repeated passages, and pairs likely edits where two excerpts uniquely match. An unchanged edition has no text differences. The comparison flags sentences containing explicit English obligation language and links existing approved requirements from the previous edition only when their cited text supports the match. Review newly extracted obligations before approving requirements or mappings for the new edition. Scanned pages require a text layer, and analysts should review tables, definitions, cross-references, and legal effective dates in the source.

Register systems and their controls under **Compliance → Systems** before uploading the revision. A report lists systems from those links as they existed at comparison time. **High** indicates an obligation change, **Critical** indicates an obligation change to a control configured with critical missing-control risk, and **Low** indicates text changes without a detected obligation change. A report shows up to 100 changes, prioritizing obligation changes and reporting the total count. Recommendations are advisory. The engine leaves approval and implementation to analysts and system owners.

Try the synthetic revision using **Synthetic** and an HTTPS citation such as `https://example.invalid/synthetic-controls-revision`. The new edition changes the privileged MFA wording used in the seeded requirement. On a fresh synthetic workspace the report lists **AUTH-001**, **Mobile Banking**, and **Payment Gateway**. [Synthetic revision](../regulatory/documents/synthetic-payment-controls-revision.txt)

## API

- `POST /v1/regulatory/documents` accepts the optional `previous_regulation_id` and persists the comparison in the same transaction as ingestion.
- `GET /v1/regulatory/changes` returns recent comparisons. `GET /v1/regulatory/changes/{document_id}` returns source references and the impact snapshot.
- `POST /v1/compliance/systems` registers a system. `POST /v1/compliance/control-systems` associates a control UUID and system UUID. The compliance catalog lists both.
- Migration `0006` adds comparisons, system records, and control links. Existing documents can serve as predecessors.
