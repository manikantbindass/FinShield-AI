# Control library and evidence mapping

Open **Compliance** to view or manage controls. Each control has a unique code within its organization, a name, a description, a requirement, implementation guidance, required evidence, the risk if the control is missing, an owner, and a lifecycle status. The control's requirement describes its implementation objective. Mappings connect it to approved, source-specific regulatory requirements, so teams can reuse a control across multiple regulations.

1. In **Regulatory Intelligence**, open the indexed document and save a requirement draft from a source passage.
2. In **Compliance**, review and approve the requirement. Map it to a control and document the mapping rationale.
3. Record and verify evidence against that mapping. Evidence records hold references to artifacts in the organization's evidence store.
4. Record an assessment with its result, risk score, rationale, and remediation recommendation. A compliant assessment requires verified evidence on the same mapping.
5. Open the mapping trace to inspect the source and passage, approved requirement, control, evidence, and latest assessment through remediation.

The synthetic workspace includes `AUTH-001` for strong authentication. Its MFA configuration supports a **Partially compliant** assessment with **High** risk. The remediation recommends expanding MFA to identified privileged and high-risk workflows. Control risk if missing is distinct from an assessment's observed risk. The assessment scale is Low (0–34), Medium (35–59), High (60–79), and Critical (80–100).

## API and migration

`GET /v1/compliance` returns the library and workflow records. Use `POST /v1/compliance/controls` to create a control and `PUT /v1/compliance/controls/{id}` to update its descriptive fields, owner, risk, and status. The control ID is the readable code, such as `AUTH-001`. The API also returns an internal UUID in `id`, which mapping requests use as `control_id`. Use `GET /v1/compliance/mappings/{id}` for the source-linked trace.

Assessments accept `COMPLIANT`, `PARTIALLY_COMPLIANT`, and `NON_COMPLIANT` as well as the legacy `PASS`, `PARTIAL`, and `FAIL` values. The API returns the canonical label in `result`, the legacy value in `status`, and the derived band in `risk_level`. Reads and writes use existing organization-scoped permissions. Control changes, approvals, evidence verification, and assessments appear in the audit log. [Permission matrix](permissions.md)

Migration `0005` preserves control IDs, approved mappings, evidence, and assessments. Existing controls enter **Needs review**, with missing ownership marked **Unassigned** and missing risk marked **Unrated**. When a previously approved mapping exists, its requirement seeds the control objective.
