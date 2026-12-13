# PostgreSQL schema

FinShield stores banking, risk, and governance records in PostgreSQL. Each domain entity uses a UUID primary key and a `created_at` timestamp with time zone. Transaction and telemetry records also store `occurred_at`, and completed investigation reviews store `reviewed_at`. Application UUIDs identify the same records across the API, database, and Neo4j projection.

## Entities and relationships

| Domain | Tables | Relationships and invariants |
| --- | --- | --- |
| Identity | `organizations`, `users`, `roles`, `permissions` | A user belongs to one organization and has one role. `role_permissions` maps roles to permissions without repeating grants on user records. `sessions`, `iam_login_state`, and `iam_session_assurance` record authentication state. |
| Banking | `customers`, `accounts`, `beneficiaries`, `devices`, `ip_addresses`, `merchants`, `transactions` | A customer can own multiple accounts. A beneficiary identifies a destination account. A transfer references its source account, beneficiary, device, IP address, and an optional merchant. Amounts are positive integers in minor units and currency codes have three uppercase letters. |
| Operational risk | `risk_scores`, `risk_factors`, `incidents`, `alerts`, `investigations` | A score belongs to exactly one transfer or `cyber_events` record and has its own factor rows. An incident references a score. Alerts and investigations reference incidents. Each incident can have one pending investigation alongside reviewed reports. A completed investigation names a reviewer distinct from its author and records the review time. |
| [Cyber assets](cyber-risk.md) | `compliance_systems`, `cyber_assets`, `cyber_asset_assessments` | Each asset shares a system UUID. An assessment references an asset and assessor in the same organization and preserves its method, factor contributions, evidence reference and optional NVD record. |
| Audit | `audit_logs` | Audit records reference the organization and, when known, the actor. `action` identifies the event and gives a polymorphic `subject_id` its context. |
| Regulatory and compliance | `regulations`, `requirements`, `controls`, `evidence`, `compliance_assessments` | Regulations have hashed source documents and `regulatory_chunks`. Requirements cite chunks. `control_mappings` link requirements and controls. An assessment can reference evidence from its own mapping. A passing assessment requires evidence, and the application verifies that evidence before saving the assessment. |
| Model governance | `models`, `model_versions`, `model_predictions`, `ai_risk_assessments` | A model owns versioned metadata. Each version can have a prediction for a given risk score and recorded assessments by named reviewers. Lifecycle and review statuses use bounded vocabularies, and prediction probabilities range from 0 to 1. |

Composite foreign keys carry `org_id` across tenant-owned relationships. Core attributes, dates, relationships, and decisions are relational columns. JSON stores event feature snapshots, reports, audit details, and version-specific model metadata.

## Indexes

- Organization and event time indexes support transfer pagination and telemetry timelines. Transfer indexes also support source-account and beneficiary history.
- Organization and status indexes support the alert queue and pending investigation lookup. Organization and creation time indexes support the recent incident, audit, regulation, model, and assessment views.
- Risk-factor contribution and latest-assessment indexes support score explanations and compliance dashboard aggregation. The pgvector HNSW index supports regulatory similarity search.

## Migrations and seed data

Run `alembic upgrade head` before deploying the API. Revision `0003` applies to databases already at `0002` and retains existing UUIDs and records. PostgreSQL validates the new rules during the migration and rolls back if existing data violates them. The migration builds indexes in the same transaction, so schedule a maintenance window for a large populated database. For a PostgreSQL SQL preview, run `alembic upgrade 0002:0003 --sql` with a PostgreSQL `DATABASE_URL`.

The Compose initialization job applies migrations and seeds the workspace. The [seed guide](../database/seeds/README.md) describes local seeding and how reruns add history to an existing demo workspace.
