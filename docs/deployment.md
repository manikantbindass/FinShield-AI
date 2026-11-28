# Deployment reference

> **FinShield AI is an independent open-source reference implementation. It is not affiliated with, endorsed by, or operated by the Reserve Bank of India (RBI), the Government of India, or any financial institution. The project uses synthetic/demo data and publicly available information for research, education, and engineering purposes.**

## Local containers and telemetry

The main Compose stack exposes only the web application on loopback. PostgreSQL, Redis and Neo4j stay on the Compose network. To enable the optional telemetry services, set `OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318` in the local `.env` and run:

```bash
docker compose --profile observability up --build -d --wait
```

Use the local dashboard with user `admin` and the generated `GRAFANA_PASSWORD`. Prometheus scrapes the API's service-level metrics on the internal network. The collector writes received OTLP spans to its local logs and can be configured to export to a managed tracing service. [Local Grafana](http://localhost:3001)

From the repository root, supply `GRAFANA_PASSWORD` through your shell environment and run `python -m scripts.check_observability`. The script checks the provisioned dashboard, queries the Prometheus request counter through Grafana, and verifies that the collector received a trace for the same request ID found in the API log. Exported request spans contain route templates, status, method, and the generated request ID. Raw URLs, query strings, headers, and bodies stay outside the trace.

## Kubernetes

The [Kustomize base](../infrastructure/kubernetes/kustomization.yaml) includes the application deployments, internal services, network policy, TLS ingress, and disruption budgets. Prepare an overlay that sets the ingress host and publicly visible `PUBLIC_ORIGIN`, ingress class, trusted images pinned by digest, replica sizing, and cluster network selectors. Store TLS material and runtime settings through the cluster secret manager. The proposal assumes internal traffic is protected by cluster networking or service mesh and externally accessible traffic is terminated over HTTPS.

| Secret scope | Required values |
| --- | --- |
| `finshield-runtime` | `DATABASE_URL`, `REDIS_URL`, `NEO4J_URI`, `NEO4J_PASSWORD`, and optional `NEO4J_USER` |
| `finshield-migration` | Privileged, short-lived `DATABASE_URL` for migrations |
| `finshield-tls` | TLS secret provisioned by the ingress certificate manager |

Provision the namespace and secrets first. Render and review the overlay, publish API and web images, then run the revision-named [Alembic Job](../infrastructure/kubernetes/migrations/job.yaml) with the desired API image and await completion before deploying workloads. Run `python -m scripts.init_graph` once with privileged Neo4j credentials and provision the first administrator with [the bootstrap script](../scripts/bootstrap_admin.py). Set runtime database permissions for the required tables and UUID inserts. Grant the runtime role insert access to the audit table and reserve deletion and retention for a privileged role.

Choose verified TLS connections for PostgreSQL, Redis, and Neo4j. Run the web service behind a gateway that applies per-client throttling before proxying. API IP limits see the proxy address in the default topology. Use a protected namespace for monitoring. Configure production telemetry retention and credentials independently of demo defaults.

## Terraform

[The AWS reference module](../infrastructure/terraform) provisions private, multi-AZ PostgreSQL and a TLS Valkey endpoint in an existing VPC. The existing cluster, graph service, workload identity, DNS, secret sync, IAM permissions, and remote state backend are operator-managed. Store state in an encrypted backend with restricted access and locking. The database owner password is managed by AWS Secrets Manager. Enable the vector extension through the migration role. Supply organization-specific cache access controls and restrict network reachability to the authorized Kubernetes workload security group.

```bash
terraform -chdir=infrastructure/terraform init -backend=false
terraform -chdir=infrastructure/terraform validate
```

Cloud changes require configuration review and environment-specific verification, including backups, restoration, load testing, identity integration, and security assessment.
