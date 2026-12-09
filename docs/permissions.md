# Workspace permission matrix

API access is scoped to the authenticated organization. The permission grants are provisioned into the database from the application role definitions. [Role definitions](../apps/api/auth.py)

| Permission | `SUPER_ADMIN` | `BANK_ADMIN` | `FRAUD_ANALYST` | `SECURITY_ANALYST` | `COMPLIANCE_OFFICER` | `AUDITOR` | `REGULATORY_ANALYST` | `GOVERNMENT_ANALYST` | `VIEWER` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `dashboard:read` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `fraud:read` | ✓ | ✓ | ✓ | — | — | — | — | — | — |
| `fraud:score` | ✓ | ✓ | ✓ | — | — | — | — | — | — |
| `graph:read` | ✓ | ✓ | ✓ | — | — | — | — | — | — |
| `cyber:read` | ✓ | ✓ | — | ✓ | — | — | — | — | — |
| `cyber:score` | ✓ | ✓ | — | ✓ | — | — | — | — | — |
| `investigation:read` | ✓ | ✓ | ✓ | ✓ | — | ✓ | — | — | — |
| `investigation:write` | ✓ | ✓ | ✓ | ✓ | — | — | — | — | — |
| `investigation:review` | ✓ | ✓ | — | — | — | — | — | — | — |
| `regulatory:read` | ✓ | ✓ | — | — | ✓ | — | ✓ | ✓ | — |
| `regulatory:write` | ✓ | ✓ | — | — | ✓ | — | ✓ | — | — |
| `compliance:read` | ✓ | ✓ | — | — | ✓ | ✓ | ✓ | ✓ | — |
| `compliance:write` | ✓ | ✓ | — | — | ✓ | — | ✓ | — | — |
| `alerts:read` | ✓ | ✓ | ✓ | ✓ | — | ✓ | — | — | — |
| `alerts:write` | ✓ | ✓ | — | — | — | — | — | — | — |
| `model:read` | ✓ | ✓ | ✓ | — | ✓ | ✓ | — | — | — |
| `model:write` | ✓ | ✓ | — | — | — | — | — | — | — |
| `audit:read` | ✓ | ✓ | — | — | — | ✓ | — | — | — |
| `reports:read` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| `users:manage` | ✓ | ✓ | — | — | — | — | — | — | — |

`SUPER_ADMIN` can provision bank administrators. Bank administrators can manage non-admin accounts in their own workspace. Investigation approval requires an authorized reviewer distinct from the report author.

## Authentication and sessions

- FinShield stores Argon2id password hashes and SHA-256 digests of the random session and CSRF tokens. Production uses HTTPS, a host-only `__Host-` session cookie with `Secure`, `HttpOnly`, and `SameSite=Strict`, and a separate host-only CSRF cookie accessible to the frontend. Login checks the exact Origin. Authenticated mutations also require the session-bound CSRF token.
- Sessions have an eight-hour expiration. Login rotates the browser session. Logout revokes that session, and account deactivation revokes all sessions for the account.
- Eight failed password checks for an active account within 15 minutes trigger a 15-minute lockout. The database retains the lock across app restarts. A successful login clears the failure state. Locked accounts return the same generic response as invalid credentials. Separate rate limits cover sign-in attempts per connection address and identifier, plus authenticated requests per user. Apply per-client address throttling at the edge for proxied traffic. [Deployment](deployment.md)
- Audit events cover sign-in, lockout, logout, CSRF rejection, permission denial, and account changes. Auth events exclude credentials and token values.

## MFA integration

Each server-issued session records its assurance level and verification time. The password route issues `PASSWORD` assurance. Existing sessions without an assurance record are treated as password sessions. An account marked `mfa_required` can access the API only with an `MFA` session created after a trusted backend authenticator has verified a second factor. Configure that factor verifier before enabling MFA for users.

Run `alembic upgrade head` before deploying the updated API. Revision `0002` creates the IAM state tables and preserves existing users and sessions.
