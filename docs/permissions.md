# Workspace permissions

All roles inherit the aggregate Dashboard. The canonical permission names and grants live in [the identity module](../apps/api/auth.py) and are provisioned into the database by bootstrap. Organizations are separate even for a `SUPER_ADMIN`.

| Role | Additional permissions |
| --- | --- |
| SUPER_ADMIN | All workspace features, including bank administrator provisioning |
| BANK_ADMIN | All workspace features, including reviewer actions and non-admin user management |
| FRAUD_ANALYST | Fraud, graph, case drafting, alerts read, model read, reports |
| SECURITY_ANALYST | Cyber events, case drafting, alerts read, reports |
| COMPLIANCE_OFFICER | Regulatory ingestion and research, control evidence and assessments, model read, reports |
| AUDITOR | Audit trail, models, alerts, reports, compliance read, investigation read |
| REGULATORY_ANALYST | Regulatory ingestion and research, control evidence and assessments, reports |
| GOVERNMENT_ANALYST | Regulatory research, compliance read, reports |
| VIEWER | Aggregate Dashboard |

A different authorized user reviews an investigation draft. Report review changes the case state. The authentication service hashes passwords with Argon2id, stores only session and CSRF token digests, revokes sessions on deactivation or logout, and rejects password-only login and existing sessions for users marked `mfa_required`.

The MFA flag is an enforcement extension point. An identity platform adapter must validate a second factor, establish a verified session, and record the authentication assurance level before MFA access is enabled. Native enrollment, recovery, and federated login are outside the current implementation.
