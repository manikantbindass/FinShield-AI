# AI investigation assistant

Open **Investigations** and enter an incident UUID or choose **Draft report** on a case in the queue. The assistant generates the Executive Summary, Incident Timeline, Affected Entities, Transaction Analysis, Graph Analysis, Risk Factors, Evidence, Recommended Actions, Confidence, and Limitations. Citations link the findings and recommendations to the underlying record references.

## Evidence and analysis

The assistant reads the incident, its trigger and risk score, the affected accounts and counterparties, and related transfers and scores from the same organization. It samples activity from seven days before through one day after the trigger, shows up to 20 transfers, and keeps the triggering transaction in the sample. A separate sample of up to 200 transfers supports graph analysis. The assistant reuses the graph fraud detectors and checks for matching Neo4j paths in a read transaction. Any missing paths are handled using the ledger-derived graph, with provenance and coverage shown in the report. [Graph fraud intelligence](graph-fraud.md)

The evidence-based summary is available without a model provider. **Use model prioritization** optionally sends fixed finding categories, counts, and ordinal indices to the configured `LLM_BASE_URL` and `LLM_MODEL`. The provider can only return a bounded ranking of existing findings. FinShield validates the response, then renders the source-backed statements locally. A missing, invalid, or unavailable response leaves the evidence-based ordering in place. Identifiers, labels, transaction amounts, IPs, and report text stay inside FinShield. [Structured output guidance](https://developers.openai.com/api/docs/guides/structured-outputs)

Confidence reports the calibrated probability of the triggering score when available. The timeline and related patterns remain investigative leads. Review their evidence and the reported bounds before making a decision.

## Review and action approval

The assistant's automated work reads evidence and generates a draft. Saving the draft places the incident in `REVIEWING`. Case review requires an authenticated `investigation:review` user from the same organization who differs from the author. The reviewer can expressly select each proposed high-impact item for manual follow-up. An approval record contains the reviewer, report ID, decision, and selected proposal IDs.

FinShield has no action-execution interface for account restrictions, payment holds, fund movement, or data deletion. A reviewer-approved recommendation is a record for manual follow-up through the organization's authorized process. [OWASP guidance on limiting agent capabilities](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/)

## API

| Endpoint | Behavior |
| --- | --- |
| `POST /v1/incidents/{incident_id}/investigation` | Creates or retrieves the incident's pending report. The optional body is `{"use_provider": true}`. |
| `GET /v1/investigations/{report_id}` | Retrieves the report snapshot and recorded high-impact proposal approvals. |
| `POST /v1/investigations/{report_id}/review` | Approves or rejects a pending report. The optional `approved_action_ids` list may contain only high-impact proposal IDs from that report and requires `decision` to be `APPROVED`. |
