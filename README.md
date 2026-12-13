# FinShield AI

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/hero.png">
  <img src="docs/assets/hero.gif" alt="FinShield AI financial risk intelligence. Fraud, cyber, compliance, and regulation.">
</picture>

[![Project status](https://img.shields.io/badge/status-reference%20implementation-304d78)](#project-scope)
[![License](https://img.shields.io/badge/license-Apache%202.0-304d78)](LICENSE)
[![Build](https://github.com/manikantbindass/FinShield-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/manikantbindass/FinShield-AI/actions/workflows/ci.yml)
[![Security](https://github.com/manikantbindass/FinShield-AI/actions/workflows/security.yml/badge.svg)](https://github.com/manikantbindass/FinShield-AI/actions/workflows/security.yml)
[![Docker](https://img.shields.io/badge/Docker-Compose-2465a1)](docker-compose.yml)
[![Tests](https://img.shields.io/badge/tests-API%20%2B%20browser-2465a1)](.github/workflows/ci.yml)
[![Coverage](https://img.shields.io/badge/coverage-65%25%20CI%20minimum-2465a1)](.github/workflows/ci.yml)
[![Docs](https://img.shields.io/badge/docs-architecture%20%2B%20runbooks-2465a1)](docs/architecture.md)

> **FinShield AI is an independent open-source reference implementation. It is not affiliated with, endorsed by, or operated by the Reserve Bank of India (RBI), the Government of India, or any financial institution. The project uses synthetic/demo data and publicly available information for research, education, and engineering purposes.**

FinShield AI brings explainable transaction scoring, transfer-network analytics, security telemetry, regulatory retrieval, and control evidence into one role-scoped workspace. It connects risk signals to investigations and records the human decisions behind case review, compliance assessments, and model approvals.

## Start the synthetic workspace

Requires Docker with Linux containers, Docker Compose v2, and Python 3.12 or later.

```bash
python -m pip install -c requirements.lock argon2-cffi
python -m scripts.configure_demo
docker compose up --build -d --wait
```

Open [http://localhost:3000](http://localhost:3000), sign in as `analyst@example.invalid`, and enter the password you chose. The initialization job applies migrations and creates the synthetic workspace. Use the exact hostname `localhost` for browser sign-in.

For a demo `.env` from an earlier version, run `python -m scripts.configure_demo --migrate` before starting Compose. It replaces the stored sign-in password with its Argon2id hash and keeps your existing sign-in password and datastore settings.

1. Open **Fraud Intelligence** and select **Explain** to see the score factors for a transaction.
2. Open **Risk Networks** to inspect transfer edges, shared-device signals, and circular transfer candidates.
3. Search **Regulatory Intelligence** for “What does the payment security standard say about privileged authentication?” and inspect the cited synthetic passage.
4. Open **Compliance** to trace the sample authentication requirement, `AUTH-001`, evidence, assessment, and remediation.
5. Draft a report from **Investigations**. A separate authorized administrator can approve or reject it.

```bash
docker compose down
```

For local Python/Node development, testing, and dependency updates, see [Development](docs/development.md).

## Workspace

| Workflow | What the application provides |
| --- | --- |
| Fraud intelligence | Transaction list, risk scores, contributing factors, synthetic model comparison, and human model approval |
| Transfer networks | Neo4j account projection, React Flow explorer, components, centrality, communities, transfer motifs, and shared infrastructure |
| Investigation | Evidence-linked incident reports, optional model prioritization, and separate human review. [Investigation assistant](docs/investigation-assistant.md) |
| Regulatory intelligence | Text, HTML, and text-PDF ingestion, source metadata, tenant-scoped vector retrieval, excerpt citations, and abstention |
| Compliance | Editable control library, source-linked mappings, verified evidence, assessment, remediation, and system inventory |
| [Cyber risk](docs/cyber-risk.md) | Assess technology assets with eight explainable factors and optional NVD severity records. Review authentication, endpoint, credential, and privilege-change events. |
| Operations | Alerts, aggregate JSON reports, identity administration, model review history, audit records, metrics, and tracing |

### Risk overview

![FinShield AI dashboard with synthetic score cards, daily risk trend, networks, and recent incidents](docs/assets/dashboard.png)

### Risk networks

![FinShield AI Risk Networks explorer showing synthetic accounts and directed transfer relationships](docs/assets/risk-network.png)

## Architecture

```mermaid
flowchart LR
  U[Analyst browser] --> W[Next.js workspace and same-origin proxy]
  W --> A[FastAPI identity and domain API]
  A --> P[(PostgreSQL with pgvector)]
  A --> C[(Redis rate limits)]
  A --> G[(Neo4j graph projection)]
  A --> E[Fraud, cyber, graph, and compliance engines]
  E --> M[Approved local model / explainable rules]
  E --> R[Indexed passages and optional LLM reranking]
  A --> O[Prometheus and OpenTelemetry]
  O --> D[Grafana and trace collector]
```

[Architecture](docs/architecture.md) · [Database](docs/database.md) · [Graph fraud intelligence](docs/graph-fraud.md) · [Development](docs/development.md) · [Deployment](docs/deployment.md) · [Permissions](docs/permissions.md) · [Regulatory ingestion](regulatory/ingestion/README.md) · [Regulatory changes](docs/regulatory-changes.md) · [Control mapping](docs/compliance.md) · [Model governance](docs/model-governance.md) · [Branding](docs/branding.md)

## Project scope

This is a research and engineering reference platform for synthetic data and approved public documents. The deployment baseline assumes operator-managed identity integration, data services, secret delivery, and validation. Local password authentication has an MFA enforcement boundary. An external second-factor challenge or identity provider integration is required to sign in with MFA-enabled accounts. Synthetic fraud performance and rule thresholds require independent validation before any operational use.

Read the [contribution guide](CONTRIBUTING.md), [security policy](SECURITY.md), [governance](GOVERNANCE.md), and [Apache 2.0 license](LICENSE).
