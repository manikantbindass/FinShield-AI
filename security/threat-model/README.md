# Threat model

## Boundaries

Browser traffic crosses the TLS ingress and the trusted Next.js proxy. FastAPI owns identity and authorization. PostgreSQL, Redis and Neo4j are internal components. Optional LLM egress carries an explicitly submitted search query and selected indexed passages. CI builds from source and pulls published dependencies and images.

| Threat | Current control | Deployment responsibility |
| --- | --- | --- |
| Session theft or cross-site mutation | Argon2id, opaque cookie, CSRF digest, exact origin, session expiry | TLS, identity integration, gateway rate limits |
| Tenant data exposure | Role checks, tenant predicates, composite foreign keys, tests | Enforce datastore isolation at the network and credential layers |
| Credential guessing | Per-account and per-address request limits, generic errors, denial events | Monitor abuse and deploy trusted edge controls |
| Unsafe PDF input | Type, request size, page and output caps | Process untrusted bulk documents in an isolated worker with resource budgets |
| Regulatory hallucination or prompt injection | Source excerpts, local relevance checks, abstention, provider indices only | Establish publisher provenance and approved content policy |
| Unsafe model | Human review, model cards, immutable artifact mount guidance | Independently validate model behavior and model artifacts |
| Unsafe automated disposition | Draft and second-user approval workflow with no external action connector | Apply independent authorization to any added external tools |
| Supply chain and secret leakage | Versioned lockfiles, Gitleaks, dependency and image scanning, SBOM | Pin approved digests and configure signed release provenance |
| Audit tampering | Transactional append events and authorized reads | Restrict database writes and export to tamper-resistant storage |
