# Graph fraud intelligence

Open **Risk Networks** for the account overview. Filter by transfer window or detection type, then select a finding to highlight its accounts. Choose an account to inspect linked customers, devices, pseudonymous IP addresses, merchants, transfers, beneficiaries, and counterparties. The entity inspector lists incoming and outgoing relationships and lets you continue from another account.

## Graph model

```mermaid
flowchart LR
  S[Customer] -->|OWNS| A[Account]
  A -->|SENT| T[Transaction]
  T -->|PAID| B[Beneficiary]
  B -->|CREDITS| R[Receiving account]
  C[Receiving customer] -->|OWNS| R
  A -->|USED| D[Device]
  A -->|CONNECTED_FROM| I[IP address]
  A -->|SHOPS_AT| M[Merchant]
```

PostgreSQL supplies the transfer snapshot, and Neo4j projects its relationships using `(org, id)` uniqueness constraints and idempotent `MERGE` operations. Each transfer also records the device, IP entity, and optional merchant used on that event. Those links let the API read back the precise relationship even when an account uses multiple devices or merchants. The Neo4j read verifies both account owners and all selected transfer paths. [Cypher MERGE](https://neo4j.com/docs/cypher-manual/current/clauses/merge/)

The authenticated `/v1/graph` and `/v1/graph/accounts/{account_id}` routes require `graph:read` and accept `days` from 1 through 90. The overview analyzes up to 3,000 recent tenant transfers and renders the top 32 accounts. The account view shows six recent direct transfers and up to four other transfers involving their counterparties. Exploring a shared device or IP focuses the view on that entity and samples one transfer per connected source account. Customer and IP labels use UUID references. When Neo4j is absent in local development, the same algorithms and explorer use the relational projection.

## Signals and metrics

| Result | Definition |
| --- | --- |
| Connected components | Groups joined by a transfer path, ignoring transfer direction. |
| Degree centrality | Unique counterparties divided by the number of other accounts in the transfer sample. The inspector also shows separate inbound and outbound counts. |
| Suspicious communities | Transfer-weighted modularity groups with at least two implicated accounts and two distinct signal types across their members. |
| Fan-in / fan-out | An account receives from or sends to at least three distinct counterparties. |
| Circular transfers | A directed loop through two to four accounts. Evidence lists the latest sampled transfer on each edge in loop order. |
| Common devices / IPs | At least two source accounts use the same device or pseudonymous IP entity. |
| Rapid transfer chains | Two strictly ordered transfers connect three different accounts within ten minutes. Evidence includes the transfer IDs and elapsed time. |

Each signal type exposes up to 30 findings. Cycle enumeration stops at that limit plus one to mark an incomplete count. Treat the results as leads for analyst review. [Graph community algorithm](https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.community.modularity_max.greedy_modularity_communities.html)
