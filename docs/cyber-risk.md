# Cyber risk for financial assets

Open **Cyber Risk → Asset risk** to register a system or select an existing asset. The register ranks assets by their latest score. An unassessed asset has no score. The dashboard's cyber trend continues to track individual security events.

Apply Alembic revision `0007` with `alembic upgrade head` before using the register. Running the demo seed again adds missing examples without changing saved assessments. It creates one unassessed example in each category and assigns no vulnerabilities.

## Assess an asset

1. Select an API, server, database, payment gateway, mobile application, internet banking service, identity provider, cloud service, Kubernetes cluster or third-party service.
2. Record the inputs below from a documented review. Use a reference to the review record, without credentials, customer data or sensitive findings. Leave the asset unassessed if a required input is unknown. Zero is a measured value.
3. Choose **Internal assessment** for an analyst rating or **NVD public record** for one confirmed applicable CVE. Choose **Calculate and save** to see the contributions ranked by points. Use **New assessment** after a change. Earlier results remain available in the history.

## Scoring policy

`asset-risk-v1` is a prioritization rule. Its weights are project defaults and need validation against the institution's own risk appetite. The score does not estimate incident probability. Vulnerability severity has the largest weight. Asset importance and exploitability each carry 15 points. Caps keep a long patch delay or repeated incidents from dominating the result.

| Input | Meaning | Full weight at | Points |
| --- | --- | ---: | ---: |
| `asset_criticality` | Importance to essential banking operations | 100 | 15 |
| `vulnerability_severity` | Documented internal severity or NVD primary CVSS base score | 10 | 20 |
| `exploitability` | Analyst rating of feasibility under current conditions | 100 | 15 |
| `exposure` | Reachability across trust boundaries | 100 | 10 |
| `patch_age_days` | Days since the oldest outstanding applicable patch became available | 90 | 10 |
| `incident_history` | Confirmed incidents involving this asset in the past 12 months | 5 | 10 |
| `dependency_risk` | Risk inherited from upstream services and suppliers | 100 | 10 |
| `business_impact` | Expected customer, financial and service consequences of this finding | 100 | 10 |

Use whole numbers from 0 to 100 for the five ratings. Severity accepts 0–10 with one decimal place. Patch age accepts 0–36,500 days and incident history accepts 0–1,000,000 incidents. Each contribution is `weight × min(input, cap) / cap`, rounded to two decimals. For example, 45 days contributes 5 of the 10 patch points. Add the contributions and round to the nearest integer with halves rounded up. Levels are **Low** 0–34, **Medium** 35–59, **High** 60–79 and **Critical** 80–100.

## Evidence and public data

The analyst verifies applicability and supplies a review reference. FinShield cannot verify the contents of an internal reference. For public records the server sends only the supplied CVE identifier to the [NVD vulnerability API](https://nvd.nist.gov/developers/vulnerabilities). It requires one matching record and takes a supported primary CVSS base score, preferring 4.0, then 3.1, then 3.0. It preserves the CVE link, metric source, version, score and retrieval time. The analyst supplies the separate exploitability rating. The application performs no asset scanning.

If a record is missing, rejected, mismatched or lacks a supported score, the API returns 422. Network and upstream HTTP failures return 503. Neither case saves an assessment or substitutes a default. A new assessment performs a fresh lookup when the public source is selected.

This product uses data from the NVD API but is not endorsed or certified by the NVD.

## API

Reads require `cyber:read`. Writes require `cyber:score` and the standard authenticated session and CSRF token. Registrations and assessments create audit entries. All operations are scoped to the signed-in organization.

| Path | GET | POST |
| --- | --- | --- |
| `/v1/cyber/assets` | Assets with latest scores | Supply `name` and `asset_type`. Reuses an existing Compliance system by case-insensitive name. |
| `/v1/cyber/assets/{asset_id}/assessments` | Latest 100 assessments, newest first | Supply the seven non-severity inputs above, `evidence_reference` (3–256 characters), and exactly one of `vulnerability_severity` or `cve_id`. |
