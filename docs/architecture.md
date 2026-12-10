# Architecture

> **FinShield AI is an independent open-source reference implementation. It is not affiliated with, endorsed by, or operated by the Reserve Bank of India (RBI), the Government of India, or any financial institution. The project uses synthetic/demo data and publicly available information for research, education, and engineering purposes.**

## Technology stack

| Layer | Implementation | Verification |
| --- | --- | --- |
| Web | Next.js, TypeScript, Tailwind CSS, source-owned shadcn/ui components, React Query, React Hook Form, Zod, Recharts, and React Flow | Next.js production build and Playwright browser workflows |
| API | Python, FastAPI, Pydantic, SQLAlchemy, and Alembic | API tests and clean database initialization in Compose |
| ML and regulatory retrieval | scikit-learn, XGBoost, SHAP, 384-dimensional hashed embeddings, pgvector, source-grounded RAG, and optional OpenAI-compatible reranking | Synthetic model benchmark and authenticated retrieval tests |
| Datastores | PostgreSQL for application state and vectors, Neo4j for relationship projection, and Redis for request limits | Docker Compose and browser integration |
| Deployment | Docker, Kubernetes, Terraform, and GitHub Actions | Compose startup, rendered Kubernetes manifests, and Terraform validation |
| Security | Trivy, Semgrep, Gitleaks, OWASP ZAP, npm and Python dependency audits, and CycloneDX SBOMs | Security workflow and uploaded reports |
| Observability | OpenTelemetry, Prometheus, Grafana, and structured request logs | Compose smoke check from an API request to a Grafana metric and correlated collector trace |

The current ML workloads use CPU-based estimators and hashed term vectors. PyTorch is a conditional choice for a future workload that requires tensor models.

## Data flow

1. A Next.js server proxies same-origin browser API calls to FastAPI. Only the versioned API is forwarded.
2. The API resolves an opaque browser session, checks application permissions and organization, and requires an exact origin and a session-bound token for mutations.
3. PostgreSQL is the transactional system of record. Composite foreign keys prevent cross-organization references and UUIDs identify entities. Tenant predicates are applied at the API and services.
4. Redis stores distributed request counters. Neo4j materializes a tenant-scoped projection from bounded relational transfer rows. NetworkX runs graph analytics on that sample.
5. Regulatory text, HTML, and PDF ingestion records the source, publication metadata, content hash, and page-aware passage vectors. Retrieval verifies the question's specific terms within indexed excerpts before citing them. [Regulatory ingestion](../regulatory/ingestion/README.md)
6. Changes and their audit records commit together where applicable. Application logs record route templates, status, latency, and a generated request ID. With OTLP enabled, each application request's trace and span IDs appear in the corresponding structured log.

```mermaid
erDiagram
  ORGANIZATION ||--o{ USER : contains
  ORGANIZATION ||--o{ ACCOUNT : contains
  CUSTOMER ||--o{ ACCOUNT : owns
  ACCOUNT ||--o{ TRANSACTION : sends
  BENEFICIARY ||--o{ TRANSACTION : receives
  TRANSACTION ||--o| RISK_SCORE : scored_as
  CYBER_EVENT ||--o| RISK_SCORE : scored_as
  RISK_SCORE ||--o{ RISK_FACTOR : explains
  RISK_SCORE ||--o{ INCIDENT : flags
  INCIDENT ||--o{ ALERT : raises
  INCIDENT ||--o{ INVESTIGATION : documents
  REGULATION ||--o{ REGULATORY_CHUNK : indexed_as
  REGULATORY_CHUNK ||--o{ REQUIREMENT : supports
  REQUIREMENT ||--o{ CONTROL_MAPPING : maps
  CONTROL ||--o{ CONTROL_MAPPING : implements
  CONTROL_MAPPING ||--o{ EVIDENCE : contains
  CONTROL_MAPPING ||--o{ COMPLIANCE_ASSESSMENT : assessed_as
  MODEL ||--o{ MODEL_VERSION : publishes
  MODEL_VERSION ||--o{ MODEL_PREDICTION : produces
```

## Domain behavior

- **Risk scores** use bounded rules in the default workspace. Fraud and cyber overview cards show 14-day means. Compliance averages the latest assessment per mapping. The overall card averages available domains equally. The daily chart uses fraud and cyber observations and displays absent days as gaps.
- **Network analytics** use a tenant-scoped Neo4j transfer projection for account metrics, fraud signals, and the React Flow explorer. Evidence includes ordered transfer references and shared device or IP entities. [Graph fraud intelligence](graph-fraud.md)
- **Investigations** assemble a source-linked timeline, risk scores, account relationships and findings. A different authorized reviewer approves the report and explicitly selects high-impact proposals for manual follow-up. [Investigation assistant](investigation-assistant.md)
- **Privacy** list and report routes use tenant-scoped UUIDs, account labels, aggregate scores, and necessary operational fields. Reports omit customer names and raw IP addresses. The MVP assumes a synthetic population and application-level isolation. Deployment controls must include workload and datastore access policies.

The service packages under `services/` run in the API process. The documented Compose topology starts separate containers for stateful dependencies so their operational behavior can be exercised.
