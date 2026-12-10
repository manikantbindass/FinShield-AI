"use client";

import { useState, type ReactNode } from "react";
import { Badge } from "@/components/dashboard";
import { Button } from "@/components/ui/button";

type Citation = { ref?: string; id: string; type: string; label?: string };
type Trace = { id: string; time: string; kind: string; phase?: string; evidence_ref?: string };
type Transfer = Trace & { from_account: string; to_account: string; amount_minor: number; currency: string;
  risk?: { score: number; level: string; evidence_ref: string } | null };
type Finding = { kind: string; statement: string; evidence_refs: string[] };
type Action = { id: string; label: string; impact: "review" | "high"; evidence_refs: string[] };
type Facts = {
  executive_summary: string;
  incident_timeline: Trace[];
  affected_entities: string[];
  entity_details?: { type: string; id: string; label: string; role?: string; evidence_ref?: string }[];
  transaction_analysis: { related_transactions: number; transactions: Transfer[]; window_start?: string; window_end?: string;
    unscored_transactions?: number; totals_minor_by_currency?: Record<string, number> };
  graph_analysis: { transfer_sample: number; components: number; projection?: string; neo4j_verified_transfers?: number;
    patterns: { type: string; account_count?: number; nodes: string[]; evidence_refs?: string[] }[] };
  risk_factors: { label: string; contribution: number; evidence_ref?: string }[];
  evidence: Citation[];
  recommended_actions: string[];
  action_plan?: Action[];
  findings?: Finding[];
  narrative?: { source: string; finding_indices?: number[] };
  confidence: number | null;
  limitations: string[];
};
export type InvestigationReport = {
  id: string; author_id: string; review_state: string; approved_action_ids?: string[]; report: Facts;
};

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="investigation-field"><h3>{title}</h3>{children}</section>;
}

const humanize = (value: string) => value.replaceAll("_", " ");
const localTime = (value: string) => new Date(value).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });
const money = (amount: number, currency: string) => new Intl.NumberFormat("en-IN", { style: "currency", currency }).format(amount / 100);

export function InvestigationReportView({ entry, canReview, busy, onReview }: {
  entry: InvestigationReport; canReview: boolean; busy: boolean;
  onReview: (decision: "APPROVED" | "REJECTED", actionIds: string[]) => void;
}) {
  const [approved, setApproved] = useState<string[]>([]);
  const report = entry.report;
  const actions = report.action_plan ?? report.recommended_actions.map((label, index) => ({ id: String(index), label, impact: "review", evidence_refs: [] }));
  const entities: NonNullable<Facts["entity_details"]> = report.entity_details ??
    report.affected_entities.map((id) => ({ type: "account", id, label: id.slice(0, 8) }));
  const highImpact = actions.filter((action) => action.impact === "high");
  const sources = new Map(report.evidence.filter((item) => item.ref).map((item) => [item.ref!, item]));
  const accountLabels = new Map(report.entity_details?.map((entity) => [entity.id, entity.label]));
  const account = (id: string) => accountLabels.get(id) ?? id.slice(0, 8);
  const pending = canReview && entry.review_state === "PENDING";
  const references = (refs: (string | undefined)[] = []) => <span className="investigation-citations">
    {[...new Set(refs)].flatMap((ref) => {
      const item = ref ? sources.get(ref) : undefined;
      return item ? [<a key={ref} href={`#evidence-${ref}`} title={item.id}>{humanize(item.type)} {item.id.slice(0, 8)}</a>] : [];
    })}
  </span>;
  return <article className="investigation-report" aria-label="Investigation report">
    <div className="investigation-status"><Badge value={entry.review_state} />
      {report.narrative?.source === "provider-prioritized" && <span>Model-prioritized findings</span>}</div>
    <Section title="Executive Summary"><p>{report.executive_summary}</p>
      {references((report.narrative?.finding_indices ?? []).flatMap((index) => report.findings?.[index]?.evidence_refs.slice(0, 2) ?? []))}
    </Section>
    <Section title="Incident Timeline"><ol className="investigation-timeline">
      {report.incident_timeline.map((item) => <li key={`${item.kind}/${item.id}`}>
        <time dateTime={item.time}>{localTime(item.time)} IST</time>
        <strong className="capitalize">{humanize(item.kind)}</strong>
        {item.phase && <span className="capitalize">{item.phase}</span>}{references([item.evidence_ref])}
      </li>)}
    </ol></Section>
    <Section title="Affected Entities"><ul className="investigation-entities">
      {entities.map((entity) =>
        <li key={`${entity.type}/${entity.id}`}><span className="capitalize">{humanize(entity.type)}</span> <strong>{entity.label}</strong>
          {entity.role && <span>{entity.role}</span>}{references([entity.evidence_ref])}</li>)}
    </ul></Section>
    <Section title="Transaction Analysis">
      <p>{report.transaction_analysis.related_transactions} sampled transfers
        {report.transaction_analysis.unscored_transactions !== undefined && ` · ${report.transaction_analysis.unscored_transactions} unscored`}</p>
      {report.transaction_analysis.window_start && report.transaction_analysis.window_end &&
        <small>{localTime(report.transaction_analysis.window_start)} to {localTime(report.transaction_analysis.window_end)} IST</small>}
      {!!report.transaction_analysis.transactions.length && <div className="table-scroll investigation-transfers">
        <table><thead><tr><th>Transfer</th><th>From</th><th>To</th><th>Amount</th><th>Risk</th></tr></thead>
          <tbody>{report.transaction_analysis.transactions.map((transfer) => <tr key={transfer.id}>
            <td>{transfer.evidence_ref ? references([transfer.evidence_ref]) : <code title={transfer.id}>{transfer.id.slice(0, 8)}</code>}</td>
            <td>{account(transfer.from_account)}</td><td>{account(transfer.to_account)}</td><td>{money(transfer.amount_minor, transfer.currency)}</td>
            <td>{transfer.risk ? <>{transfer.risk.score}/100 {references([transfer.risk.evidence_ref])}</> : "—"}</td>
          </tr>)}</tbody></table>
      </div>}
      {!!Object.keys(report.transaction_analysis.totals_minor_by_currency ?? {}).length && <p>Sample totals {Object.entries(report.transaction_analysis.totals_minor_by_currency ?? {}).map(([currency, amount]) => money(amount, currency)).join(" · ")}</p>}
    </Section>
    <Section title="Graph Analysis"><p>{report.graph_analysis.transfer_sample} sampled transfers · {report.graph_analysis.components} components
      {report.graph_analysis.projection && ` · ${report.graph_analysis.projection === "neo4j" ? "Neo4j verified" : "Ledger-derived graph"}`}</p>
      {report.graph_analysis.patterns.length ? <ul>{report.graph_analysis.patterns.map((pattern, index) =>
          <li key={index}><span className="capitalize">{pattern.type}</span> · {pattern.account_count ?? pattern.nodes.length} accounts {references(pattern.evidence_refs)}</li>)}</ul> : <p>No linked patterns in this sample.</p>}
    </Section>
    <Section title="Risk Factors">{report.risk_factors.length ? <ul>{report.risk_factors.map((factor, index) =>
      <li key={factor.evidence_ref ?? index}>{factor.label} · {factor.contribution} {references([factor.evidence_ref])}</li>)}</ul> : <p>No recorded risk factors.</p>}</Section>
    <Section title="Evidence"><ul className="investigation-evidence">{report.evidence.map((item) =>
      <li key={`${item.type}/${item.id}`} id={item.ref ? `evidence-${item.ref}` : undefined}>
        <strong className="capitalize">{item.label ?? humanize(item.type)}</strong> <code>{item.id}</code>
      </li>)}</ul></Section>
    <Section title="Recommended Actions"><ul>{actions.map((action) =>
      <li key={action.id}>{action.label} {action.impact === "high" && <span className="investigation-impact">
        {entry.approved_action_ids?.includes(action.id) ? "Approved for manual follow-up" : "Human approval required"}
      </span>} {references(action.evidence_refs)}</li>)}</ul></Section>
    <Section title="Confidence"><p>{report.confidence == null ? "No calibrated source probability is available." : `${(100 * report.confidence).toFixed(1)}% from the triggering risk model.`}</p></Section>
    <Section title="Limitations"><ul>{report.limitations.map((item) => <li key={item}>{item}</li>)}</ul></Section>
    {pending && <div className="investigation-review">
      {highImpact.length > 0 && <fieldset><legend>High-impact follow-up</legend>
        {highImpact.map((action) => <label key={action.id}><input type="checkbox" checked={approved.includes(action.id)}
          onChange={(event) => setApproved((items) => event.target.checked ? [...items, action.id] : items.filter((id) => id !== action.id))} />
          Approve for manual follow-up · {action.label}</label>)}
      </fieldset>}
      <div className="section-actions"><Button variant="outline" disabled={busy} onClick={() => onReview("APPROVED", approved)}>Approve report</Button>
        <Button variant="outline" disabled={busy} onClick={() => onReview("REJECTED", [])}>Reject report</Button></div>
    </div>}
  </article>;
}
