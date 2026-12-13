"use client";

import { useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownToLine, ArrowRight, ExternalLink, Plus, Search } from "lucide-react";
import { z } from "zod";
import { api, type Profile } from "@/lib/api";
import { Badge, Empty } from "@/components/dashboard";
import { CyberAssets } from "@/components/cyber-assets";
import { EntityDiagram, NetworkDiagram, PatternList, type AccountGraph, type Network, type NetworkSignal } from "@/components/network";
import { InvestigationReportView, type InvestigationReport } from "@/components/investigation-report";
import { Button } from "@/components/ui/button";

type Row = Record<string, unknown> & { id: string };
type Column = { key: string; label: string; render?: (row: Row) => ReactNode };
type ControlField = { name: string; label: string; kind?: string; values?: { value: string; label: string }[]; optional?: boolean; accept?: string; defaultValue?: string };
const choice = (...values: string[]) => values.map((value) => ({ value, label: value.replaceAll("_", " ") }));
const descriptions: Record<string, string> = {
  fraud: "Review transaction scores and the factors behind them.",
  networks: "Inspect connected accounts, transfer patterns, and shared infrastructure.",
  investigations: "Build evidence-based case reports and route them for review.",
  regulatory: "Search indexed guidance and trace answers to source passages.",
  compliance: "Map requirements to controls, verify evidence, and document remediation.",
  cyber: "Assess technology assets and review authentication and endpoint events.",
  governance: "Track documented model limitations, review decisions, and mitigations.",
  models: "Inspect fraud model versions, benchmark results, and lifecycle decisions.",
  alerts: "Triage events flagged by the fraud and cyber engines.",
  audit: "Review recorded authentication and workspace changes.",
  reports: "Review and export aggregate risk measures.",
  administration: "Provision workspace users and manage their access.",
};

const idColumn: Column = { key: "id", label: "Reference", render: ({ id }) => <code className="short-id" title={id}>{id.slice(0, 8)}</code> };
const badgeColumn = (key: string, label: string): Column => ({ key, label, render: (row) => row[key] ? <Badge value={String(row[key])} /> : "—" });
const cell = (value: unknown) => value === null || value === undefined ? "—" :
  typeof value === "boolean" ? (value ? "Yes" : "No") : typeof value === "object" ? JSON.stringify(value) : String(value);
const dated = (key: string, label: string): Column => ({ key, label, render: (row) => {
  const value = row[key];
  return typeof value === "string" ? new Date(/(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? value : value + "Z")
    .toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" }) : "—";
} });

function Table({ rows, columns, action }: { rows: Row[]; columns: Column[]; action?: (row: Row) => ReactNode }) {
  if (!rows.length) return <Empty>No records found.</Empty>;
  return <div className="table-scroll"><table><thead><tr>
    {columns.map(({ key, label }) => <th key={key}>{label}</th>)}{action && <th>Action</th>}
  </tr></thead><tbody>{rows.map((row) => <tr key={row.id}>
    {columns.map(({ key, render }) => <td key={key}>{render ? render(row) : cell(row[key])}</td>)}
    {action && <td>{action(row)}</td>}
  </tr>)}</tbody></table></div>;
}

function Panel({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return <section className="panel section-panel"><div className="panel-head"><div><h2>{title}</h2>{description && <p>{description}</p>}</div></div>{children}</section>;
}

function useData<T>(path: string, profile: Profile) {
  return useQuery({ queryKey: ["data", profile.org_id, path], queryFn: () => api<T>(path) });
}

function useWrite(profile: Profile) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, body, method = "POST" }: { path: string; body?: unknown; method?: string }) => api(path, { method, body, profile }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ["data", profile.org_id] });
      void client.invalidateQueries({ queryKey: ["dashboard", profile.org_id] }); },
  });
}

function Read<T>({ path, profile, children }: { path: string; profile: Profile; children: (data: T) => ReactNode }) {
  const query = useData<T>(path, profile);
  if (query.isPending) return <Empty>Loading…</Empty>;
  if (query.error) return <Empty><p role="alert">{query.error.message}</p><Button variant="outline" onClick={() => query.refetch()}>Retry</Button></Empty>;
  return children(query.data);
}

function Form({ title, fields, submit, busy }: {
  title: string; fields: ControlField[]; submit: (data: FormData) => void; busy: boolean;
}) {
  return <details className="form-disclosure"><summary><Plus size={16} />{title}</summary>
    <form className="inline-form" onSubmit={(event: FormEvent<HTMLFormElement>) => {
      event.preventDefault(); submit(new FormData(event.currentTarget));
    }}>
      {fields.map(({ name, label, kind = "text", values, optional, accept, defaultValue }) => <label key={name}>{label}
        {values ? <select name={name} required={!optional} defaultValue={defaultValue}><option value="">Choose…</option>
          {values.map(({ value, label }) => <option value={value} key={value}>{label}</option>)}</select> :
          kind === "textarea" ? <textarea name={name} maxLength={2000} required={!optional} defaultValue={defaultValue} /> :
          kind === "file" ? <input name={name} type="file" accept={accept ?? ".txt,.pdf,text/plain,application/pdf"} required={!optional} /> :
          <input name={name} type={kind} min={kind === "number" ? 0 : undefined} max={kind === "number" ? 100 : undefined} defaultValue={defaultValue}
            autoComplete={kind === "password" ? "new-password" : undefined} minLength={kind === "password" ? 14 : undefined}
            required={!optional} />}
      </label>)}
      <Button type="submit" disabled={busy}>{busy ? "Saving…" : title}</Button>
    </form>
  </details>;
}

function Message({ mutation }: { mutation: ReturnType<typeof useWrite> }) {
  return mutation.error ? <p className="notice error" role="alert">{mutation.error.message}</p> :
    mutation.isSuccess ? <p className="notice" role="status">Changes saved.</p> : null;
}

function ScoreExplorer({ profile, fraud }: { profile: Profile; fraud: boolean }) {
  const [before, setBefore] = useState<string[]>([]);
  const path = fraud ? "/fraud/transactions" : "/cyber/events";
  const cursor = before.at(-1);
  const write = useWrite(profile);
  const columns = [idColumn, fraud ? { key: "amount_minor", label: "Amount", render: (row: Row) =>
    new Intl.NumberFormat("en-IN", { style: "currency", currency: String(row.currency) }).format(Number(row.amount_minor) / 100) }
    : { key: "kind", label: "Event", render: (row: Row) => String(row.kind).replaceAll("_", " ") },
  dated("occurred_at", "Time (IST)"), { key: "score", label: "Score" }, badgeColumn("level", "Risk")];
  const explanation = write.data as { method: string; risk_score: number; risk_level: string; reasons: string[] } | undefined;
  return <Panel title={fraud ? "Transaction activity" : "Security events"}>
    <Read<Row[]> path={path + (cursor ? "?before=" + cursor : "")} profile={profile}>{(rows) => <>
      <Table rows={rows} columns={columns} action={profile.permissions.includes(fraud ? "fraud:score" : "cyber:score") ? (row) =>
        <Button variant="outline" disabled={write.isPending} onClick={() => write.mutate({ path: path + "/" + row.id + "/score" })}>
          {row.score === null ? "Score" : "Explain"}</Button> : undefined} />
      {fraud && <div className="section-actions">
        <Button variant="outline" disabled={!before.length} onClick={() => setBefore(before.slice(0, -1))}>Previous</Button>
        <Button variant="outline" disabled={rows.length < 30} onClick={() => setBefore([...before, rows.at(-1)!.id])}>Next <ArrowRight size={15} /></Button>
      </div>}</>}</Read>
    {write.error && <Message mutation={write} />}
    {explanation && <div className="result"><h3>Risk explanation</h3>
      <p><strong>{explanation.risk_score}/100</strong> <Badge value={explanation.risk_level} /> · {explanation.method}</p>
      {explanation.reasons.length ? <ul>{explanation.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul> : <p>No material factors contributed to this score.</p>}
    </div>}
  </Panel>;
}

function Investigation({ profile }: { profile: Profile }) {
  const draft = useWrite(profile);
  const review = useWrite(profile);
  const [opened, setOpened] = useState<string>();
  const [incidentId, setIncidentId] = useState("");
  const [useProvider, setUseProvider] = useState(false);
  const [inputError, setInputError] = useState("");
  const canDraft = profile.permissions.includes("investigation:write");
  const draftIncident = (candidate: string) => {
    const identifier = z.uuid().safeParse(candidate.trim());
    if (!identifier.success) { setInputError("Enter a valid incident UUID."); return; }
    setInputError("");
    setIncidentId(identifier.data);
    review.reset();
    draft.mutate({ path: `/incidents/${identifier.data}/investigation`, body: { use_provider: useProvider } }, {
      onSuccess: (data) => setOpened((data as { id: string }).id),
    });
  };
  return <>
    <Panel title="Investigation assistant" description="Follow incident evidence and route recommendations to a human reviewer.">
      {canDraft && <form className="investigation-draft" onSubmit={(event) => { event.preventDefault(); draftIncident(incidentId); }}>
        <label>Incident ID<input value={incidentId} onChange={(event) => setIncidentId(event.target.value)} maxLength={36}
          autoComplete="off" spellCheck={false} required placeholder="Incident UUID" /></label>
        <label className="investigation-checkbox"><input type="checkbox" checked={useProvider} onChange={(event) => setUseProvider(event.target.checked)} />Use model prioritization</label>
        <Button disabled={draft.isPending}>{draft.isPending ? "Drafting…" : "Generate report"}</Button>
      </form>}
      {inputError && <p className="notice error" role="alert">{inputError}</p>}
      {draft.error && <Message mutation={draft} />}
      <div className="investigation-queue"><Read<Row[]> path="/incidents" profile={profile}>{(rows) =>
      <Table rows={rows} columns={[idColumn, { key: "title", label: "Incident" }, badgeColumn("severity", "Severity"), badgeColumn("state", "Status")]}
        action={canDraft ? (row) => row.state !== "CLOSED" &&
          <Button variant="outline" disabled={draft.isPending} onClick={() => draftIncident(row.id)}>Draft report</Button> : undefined} />}</Read></div>
    </Panel>
    <Panel title="Investigation reports">
      {opened && <Read<InvestigationReport> path={`/investigations/${opened}`} profile={profile}>{(entry) =>
        <InvestigationReportView key={entry.id} entry={entry} busy={review.isPending}
          canReview={entry.author_id !== profile.id && profile.permissions.includes("investigation:review")}
          onReview={(decision, actionIds) => review.mutate({ path: `/investigations/${entry.id}/review`,
            body: { decision, approved_action_ids: actionIds } })} />}</Read>}
      <Message mutation={review} />
      <div className="investigation-queue"><Read<Row[]> path="/investigations" profile={profile}>{(rows) =>
        <Table rows={rows} columns={[idColumn, { key: "incident_id", label: "Incident ID" }, badgeColumn("review_state", "Review"), dated("created_at", "Created (IST)")] }
          action={(row) => <Button variant="outline" onClick={() => { review.reset(); setOpened(row.id); }}>Open report</Button>} />}
      </Read></div>
    </Panel>
  </>;
}

const regulatoryKinds: Record<string, string> = {
  RBI_CIRCULAR: "RBI circular", RBI_NOTIFICATION: "RBI notification", RBI_MASTER_DIRECTION: "RBI master direction",
  PUBLIC_REGULATORY_GUIDANCE: "Public regulatory guidance", PUBLIC_CYBERSECURITY_GUIDANCE: "Public cybersecurity guidance",
  SYNTHETIC: "Synthetic",
};
const kindOptions = Object.entries(regulatoryKinds).map(([value, label]) => ({ value, label }));
type Retrieval = { answer: string; sources: { id: string; title: string; publisher: string; position: number; page: number | null;
  published_on: string; source_url: string; synthetic: boolean; content: string; document_kind: string | null;
  document_number: string | null; regulation_id: string }[] };

type Edition = { title: string; published_on: string; source_url: string; synthetic: boolean };
type ChangedPassage = { page: number | null; position: number; text: string };
type ChangeImpact = {
  status: "BASELINE" | "UNCHANGED" | "CHANGED";
  severity: string;
  comparison_basis: string;
  previous_edition: Edition | null;
  new_edition: Edition;
  change_count: number;
  obligation_change_count: number;
  changes: { number: number; type: string; before: ChangedPassage | null; after: ChangedPassage | null; obligation_change: boolean }[];
  affected_requirements: { id: string; statement: string; change_number: number; source: ChangedPassage }[];
  affected_controls: { id: string; code: string; name: string; owner: string | null }[];
  affected_systems: { id: string; name: string; control_codes: string[] }[];
  recommended_actions: string[];
};

function EditionReference({ edition }: { edition: Edition }) {
  return <>{edition.synthetic ? <strong>{edition.title} · Synthetic</strong> :
    <a href={edition.source_url} target="_blank" rel="noreferrer">{edition.title} <ExternalLink size={13} /></a>} · {edition.published_on}</>;
}

function ChangeReport({ impact }: { impact: ChangeImpact }) {
  const title = { CHANGED: "Regulatory Change Detected", UNCHANGED: "No content changes detected", BASELINE: "Baseline edition" }[impact.status];
  return <article className="compliance-profile impact-report" aria-label="Compliance impact report">
    <div className="panel-head"><h3>{title}</h3>
      {impact.status === "CHANGED" && <span>Severity <Badge value={impact.severity} /></span>}</div>
    <p>New edition · <EditionReference edition={impact.new_edition} /></p>
    {impact.previous_edition && <p>Previous edition · <EditionReference edition={impact.previous_edition} /></p>}
    {impact.comparison_basis === "AMBIGUOUS" && <p>More than one predecessor matched. Select the correct earlier edition when uploading this file again.</p>}
    {impact.status === "CHANGED" && <>
      <div className="impact-columns">
        <section><h4>Affected Controls</h4>{impact.affected_controls.length ? <ul>{impact.affected_controls.map((control) =>
          <li key={control.id}><strong>{control.code}</strong> · {control.name}{control.owner && <small>{control.owner}</small>}</li>)}</ul> :
          <p>No approved controls could be linked to the changed passages.</p>}</section>
        <section><h4>Affected Systems</h4>{impact.affected_systems.length ? <ul>{impact.affected_systems.map((system) =>
          <li key={system.id}><strong>{system.name}</strong><small>{system.control_codes.join(", ")}</small></li>)}</ul> :
          <p>No systems are linked to the affected controls.</p>}</section>
      </div>
      <h4>Affected Requirements</h4>{impact.obligation_change_count > 0 ? <ul>{impact.changes.filter((change) => change.obligation_change).map((change) =>
        <li key={change.number}><a href={"#regulatory-change-" + change.number}>Change {change.number} · {change.type.toLowerCase()} obligation text</a></li>)}</ul> :
        <p>No change in explicit obligation wording was detected.</p>}
      {impact.affected_requirements.length > 0 && <><h4>Linked Approved Requirements</h4><ul>{impact.affected_requirements.map((requirement) =>
        <li key={requirement.id}>{requirement.statement} {impact.changes.some((change) => change.number === requirement.change_number) ?
          <a href={"#regulatory-change-" + requirement.change_number}>Change {requirement.change_number}</a> :
          <small>Previous edition · Passage {requirement.source.position}</small>}</li>)}</ul></>}
    </>}
    {impact.recommended_actions.length > 0 && <><h4>Recommended Actions</h4>
      <ul>{impact.recommended_actions.map((action) => <li key={action}>{action}</li>)}</ul></>}
    {impact.changes.length > 0 && <><h4>Source differences</h4>
      <p>{impact.obligation_change_count} obligation changes · {impact.change_count} total differences
        {impact.changes.length < impact.change_count && ` · Showing ${impact.changes.length}`}</p>
      <ol className="impact-differences">{impact.changes.map((change) =>
        <li key={change.number} id={"regulatory-change-" + change.number}>
          <h5>Change {change.number} · {change.type.toLowerCase()}{change.obligation_change && " · Obligation"}</h5>
          <div className="impact-columns">{([["Previous", change.before], ["New", change.after]] as const).map(([edition, passage]) => passage &&
            <blockquote key={edition}><small>{edition} · Passage {passage.position}{passage.page != null && ` · Page ${passage.page}`}</small>{passage.text}</blockquote>)}</div>
        </li>)}</ol>
    </>}
  </article>;
}

async function documentPayload(form: FormData) {
  const file = form.get("file");
  if (!(file instanceof File) || !file.size || file.size > 1_500_000) throw new Error("Choose a text, HTML, or PDF file up to 1.5 MB.");
  const name = file.name.toLowerCase();
  const media = name.endsWith(".pdf") ? "application/pdf" : /\.html?$/.test(name) ? "text/html" : name.endsWith(".txt") ? "text/plain" : undefined;
  if (!media) throw new Error("Choose a .txt, .html, .htm, or .pdf file.");
  const bytes = new Uint8Array(await file.arrayBuffer());
  let content = "";
  for (let index = 0; index < bytes.length; index += 8192) {
    content += String.fromCharCode(...bytes.subarray(index, index + 8192));
  }
  const kind = form.get("document_kind") || undefined;
  return {
    title: form.get("title") || undefined, publisher: form.get("publisher") || undefined,
    published_on: form.get("published_on") || undefined, document_number: form.get("document_number") || undefined,
    previous_regulation_id: form.get("previous_regulation_id") || undefined,
    source_url: form.get("source_url"), synthetic: kind === "SYNTHETIC", document_kind: kind, media,
    content_base64: btoa(content),
  };
}

function Regulatory({ profile }: { profile: Profile }) {
  const client = useQueryClient();
  const [document, setDocument] = useState<string>();
  const [report, setReport] = useState<string>();
  const draft = useWrite(profile);
  const ask = useMutation({
    mutationFn: (body: { question: string; document_kind?: string }) => api<Retrieval>("/regulatory/query", { method: "POST", body, profile }),
  });
  const upload = useMutation({
    mutationFn: async (form: FormData) => api<{ id: string; chunks_added: number }>("/regulatory/documents", {
      method: "POST", profile, body: await documentPayload(form),
    }),
    onSuccess: (result, form) => {
      void client.invalidateQueries({ queryKey: ["data", profile.org_id] });
      if (result.chunks_added || form.get("previous_regulation_id")) setReport(result.id);
    },
  });
  return <>
    <Panel title="Search the source library" description="Answers quote indexed passages and cite their source.">
      <form className="query-form regulatory-query" onSubmit={(event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const result = z.string().trim().min(3).max(500).safeParse(form.get("question"));
        const kind = form.get("kind");
        if (result.success) ask.mutate({ question: result.data, document_kind: typeof kind === "string" && kind ? kind : undefined });
      }}>
        <label className="sr-only" htmlFor="regulatory-query">Regulatory question</label>
        <input id="regulatory-query" name="question" placeholder="What does the synthetic standard say about privileged MFA?" required minLength={3} maxLength={500} />
        <label className="sr-only" htmlFor="regulatory-kind">Filter source category</label>
        <select id="regulatory-kind" name="kind"><option value="">All categories</option>
          {kindOptions.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
        </select>
        <Button disabled={ask.isPending}><Search size={16} /> {ask.isPending ? "Searching…" : "Search"}</Button>
      </form>
      {ask.error && <p role="alert" className="notice error">{ask.error.message}</p>}
      {ask.data && <div className="result">
        {ask.data.sources.length ? <>
          <div className="regulatory-quotes" aria-label="Cited excerpts">{ask.data.sources.map((source, index) => <blockquote key={source.id}>
            <a href={`#regulatory-source-${source.id}`} aria-label={`Source citation ${index + 1}`}>[{index + 1}]</a> {source.content}
          </blockquote>)}</div>
          <ol className="sources regulatory-sources" aria-label="Source references">{ask.data.sources.map((source) => <li key={source.id} id={`regulatory-source-${source.id}`}>
            {source.synthetic ? <strong>{source.title} · Synthetic</strong> : <a href={source.source_url} target="_blank" rel="noreferrer">
              {source.title} <ExternalLink size={14} /></a>}
            <small>{source.publisher} · {source.published_on} · Passage {source.position}{source.page && " · Page " + source.page}</small>
            {source.document_kind && !source.synthetic && <small>{regulatoryKinds[source.document_kind]}{source.document_number && ` · ${source.document_number}`}</small>}
            <button className="regulatory-passage-link" type="button" onClick={() => setDocument(source.regulation_id)}>Read indexed passages</button>
          </li>)}</ol>
        </> : <p role="status">{ask.data.answer}</p>}
      </div>}
    </Panel>
    <Panel title="Indexed documents">
      <Read<Row[]> path="/regulatory/documents" profile={profile}>{(rows) => <>
      {profile.permissions.includes("regulatory:write") && <Form title="Index a document" busy={upload.isPending} submit={(form) => upload.mutate(form)}
        fields={[{ name: "source_url", label: "Public HTTPS source", kind: "url" },
          { name: "document_kind", label: "Document category", values: kindOptions, optional: true },
          { name: "title", label: "Title override", optional: true }, { name: "publisher", label: "Publisher override", optional: true },
          { name: "published_on", label: "Publication date override", kind: "date", optional: true },
          { name: "document_number", label: "Document number override", optional: true },
          { name: "previous_regulation_id", label: "Previous edition (optional)", optional: true, values: rows.map((row) =>
            ({ value: row.id, label: cell(row.title) + " · " + cell(row.published_on) })) },
          { name: "file", label: "Document file", kind: "file", accept: ".txt,.htm,.html,.pdf,text/plain,text/html,application/pdf" }]} />}
      {upload.error && <p className="notice error" role="alert">{upload.error.message}</p>}
      {upload.isSuccess && <p className="notice" role="status">Document indexed.</p>}
      <Table rows={rows}
        columns={[{ key: "title", label: "Title" }, { key: "publisher", label: "Publisher" }, { key: "published_on", label: "Published" },
          { key: "document_kind", label: "Category", render: (row) => regulatoryKinds[String(row.document_kind)] ?? (row.synthetic ? "Synthetic" : "Unclassified") }]}
        action={(row) => <Button variant="outline" onClick={() => setDocument(row.id)}>Read passages</Button>} />
      </>}</Read>
      {document && <Read<Row[]> path={"/regulatory/documents/" + document + "/passages"} profile={profile}>{(rows) =>
        <Table rows={rows} columns={[{ key: "id", label: "Passage ID" }, { key: "position", label: "Passage" }, { key: "content", label: "Text" }]} />}</Read>}
    </Panel>
    <Panel title="Regulatory changes">
      <Read<Row[]> path="/regulatory/changes" profile={profile}>{(rows) => <Table rows={rows} columns={[
        { key: "title", label: "Document" }, { key: "previous_published_on", label: "Previous edition" },
        { key: "published_on", label: "New edition" }, badgeColumn("status", "Comparison"), badgeColumn("severity", "Severity"),
      ]} action={(row) => <Button variant="outline" onClick={() => setReport(row.id)}>Open impact report</Button>} />}</Read>
      {report && <Read<ChangeImpact> path={"/regulatory/changes/" + report} profile={profile}>{(impact) => <ChangeReport impact={impact} />}</Read>}
    </Panel>
    {document && <Panel title="Requirement candidates" description="Review each extracted quotation against its source before drafting a control requirement.">
      <Message mutation={draft} />
      <Read<{ chunk_id: string; position: number; statement: string }[]>
        path={"/regulatory/documents/" + document + "/requirement-candidates"} profile={profile}>{(rows) =>
        <Table rows={rows.map((row) => ({ id: row.chunk_id + row.statement, ...row }))}
          columns={[{ key: "position", label: "Passage" }, { key: "statement", label: "Source quotation" }]}
          action={profile.permissions.includes("compliance:write") ? (row) =>
            <Button variant="outline" disabled={draft.isPending} onClick={() => draft.mutate({
              path: "/compliance/requirements", body: { chunk_id: row.chunk_id, statement: row.statement },
            })}>Save draft</Button> : undefined} />}
      </Read>
    </Panel>}
  </>;
}

type Catalog = Record<"requirements" | "controls" | "mappings" | "evidence" | "assessments", Row[]> & {
  systems: Row[];
  control_systems: { control_id: string; system_id: string; control_code: string; system_name: string }[];
};
const field = (name: string, label: string, kind?: string): ControlField => ({ name, label, kind });
const options = (name: string, label: string, rows: Row[], key: string, optional = false): ControlField =>
  ({ name, label, optional, values: rows.map((row) => ({ value: row.id, label: String(row[key] || row.id) })) });

const controlFields = [
  field("name", "Name"), field("description", "Description", "textarea"),
  field("requirement", "Control requirement", "textarea"),
  field("implementation_guidance", "Implementation guidance", "textarea"),
  field("evidence_required", "Evidence required", "textarea"),
  { name: "risk_if_missing", label: "Risk if missing", values: choice("LOW", "MEDIUM", "HIGH", "CRITICAL") },
  field("owner", "Owner"),
  { name: "status", label: "Control status", values: choice("DRAFT", "ACTIVE", "RETIRED", "NEEDS_REVIEW") },
];

type Trace = Record<"regulation" | "passage" | "requirement" | "control" | "mapping", Row> &
  { evidence: Row[]; assessments: Row[] };

function MappingTrace({ trace }: { trace: Trace }) {
  const { regulation, passage, requirement, control, mapping, evidence, assessments } = trace;
  const latest = assessments[0];
  return <ol className="compliance-trace">
    <li><h3>Regulation</h3>
      <p>{regulation.synthetic ? <strong>{cell(regulation.title)} · Synthetic</strong> :
        <a href={String(regulation.source_url)} target="_blank" rel="noreferrer">{cell(regulation.title)} <ExternalLink size={13} /></a>}</p>
      <p>{cell(regulation.publisher)} · {cell(regulation.published_on)} · Passage {cell(passage.position)}
        {passage.page != null && <> · Page {cell(passage.page)}</>}</p>
      <details><summary>Read source passage</summary><blockquote>{cell(passage.content)}</blockquote></details>
    </li>
    <li><h3>Requirement</h3><p>{cell(requirement.statement)}</p><Badge value={String(requirement.review_state)} /></li>
    <li><h3>Control</h3><p>{cell(control.control_id)} · {cell(control.name)}</p><p>{cell(mapping.rationale)}</p></li>
    <li><h3>Evidence</h3><Table rows={evidence} columns={[
      { key: "description", label: "Evidence" }, { key: "reference", label: "Reference" }, { key: "verified", label: "Verified" },
    ]} /></li>
    <li><h3>Assessment</h3>{latest ? <>
      <Badge value={String(latest.result)} /><p>{cell(latest.rationale)}</p>
      {latest.evidence_reference != null && <p>Assessed evidence · {cell(latest.evidence_reference)}</p>}
    </> : <p>No assessment recorded.</p>}</li>
    <li><h3>Risk</h3>{latest ? <p><Badge value={String(latest.risk_level)} /> {cell(latest.risk)}/100</p> :
      <p>Pending assessment.</p>}</li>
    <li><h3>Remediation</h3><p>{latest ? cell(latest.remediation) : "Pending assessment."}</p></li>
  </ol>;
}

function Compliance({ profile }: { profile: Profile }) {
  const write = useWrite(profile);
  const edit = profile.permissions.includes("compliance:write");
  const [controlId, setControlId] = useState<string>();
  const [mappingId, setMappingId] = useState<string>();
  return <Read<Catalog> path="/compliance" profile={profile}>{(data) => {
    const control = data.controls.find((row) => row.id === controlId);
    const controls = data.controls.map((row) => ({ ...row, label: cell(row.control_id) + " · " + cell(row.name) }));
    const mappings = data.mappings.map((row) => ({ ...row, label: cell(row.control_code) + " · " + cell(row.requirement_statement) }));
    const panels: { key: "requirements" | "mappings" | "evidence" | "assessments"; title: string; create: string; columns: Column[]; fields: ControlField[]; action?: (row: Row) => ReactNode }[] = [
      { key: "requirements", title: "Requirements", create: "Draft requirement", columns: [{ key: "statement", label: "Requirement" }, badgeColumn("review_state", "Status")],
        fields: [field("chunk_id", "Indexed passage ID"), field("statement", "Requirement", "textarea")],
        action: (row) => row.review_state === "DRAFT" && <Button variant="outline" onClick={() => write.mutate({ path: "/compliance/requirements/" + row.id + "/approve" })}>Approve</Button> },
      { key: "mappings", title: "Control mappings", create: "Map control", columns: [
        { key: "control_code", label: "Control ID" }, { key: "requirement_statement", label: "Requirement" }, { key: "rationale", label: "Mapping rationale" }],
        fields: [options("requirement_id", "Approved requirement", data.requirements.filter((row) => row.review_state === "APPROVED"), "statement"),
          options("control_id", "Control", controls, "label"), field("rationale", "Rationale", "textarea")] },
      { key: "evidence", title: "Evidence", create: "Record evidence", columns: [{ key: "description", label: "Description" }, { key: "reference", label: "Reference" }, { key: "verified", label: "Verified" }],
        fields: [options("mapping_id", "Mapping", mappings, "label"), field("description", "Description", "textarea"), field("reference", "Evidence reference")],
        action: (row) => !row.verified && <Button variant="outline" onClick={() => write.mutate({ path: "/compliance/evidence/" + row.id + "/verify" })}>Verify</Button> },
      { key: "assessments", title: "Assessments", create: "Record assessment", columns: [badgeColumn("result", "Result"), badgeColumn("risk_level", "Risk level"), { key: "risk", label: "Score" },
        { key: "rationale", label: "Rationale" }, { key: "remediation", label: "Remediation" }],
        fields: [options("mapping_id", "Mapping", mappings, "label"), options("evidence_id", "Evidence", data.evidence, "description", true),
          { name: "status", label: "Assessment result", values: choice("COMPLIANT", "PARTIALLY_COMPLIANT", "NON_COMPLIANT") }, field("risk", "Risk score", "number"),
          field("rationale", "Rationale", "textarea"), field("remediation", "Remediation", "textarea")] },
    ];
    return <><Message mutation={write} />
      <Panel title="Control library">
        {edit && <Form title="Create control" fields={[field("control_id", "Control ID"), ...controlFields]} busy={write.isPending}
          submit={(form) => write.mutate({ path: "/compliance/controls", body: Object.fromEntries(form) })} />}
        <Table rows={data.controls} columns={[
          { key: "control_id", label: "Control ID" }, { key: "name", label: "Name" }, { key: "owner", label: "Owner" },
          badgeColumn("risk_if_missing", "Risk if missing"), badgeColumn("status", "Status"),
        ]} action={(row) => <Button variant="outline" onClick={() => setControlId(row.id)}>Open {cell(row.control_id)}</Button>} />
        {control && <div className="compliance-profile" key={control.id}>
          <h3>{cell(control.control_id)} · {cell(control.name)}</h3>
          <dl>{controlFields.map(({ name, label }) => <div key={name}><dt>{label}</dt><dd>{cell(control[name])}</dd></div>)}</dl>
          {edit && <Form title="Update control" fields={controlFields.map((item) => ({ ...item, defaultValue: cell(control[item.name]) }))}
            busy={write.isPending} submit={(form) => write.mutate({
              path: "/compliance/controls/" + control.id, method: "PUT", body: Object.fromEntries(form),
            })} />}
        </div>}
      </Panel>
      <Panel title="Systems" description="Register systems and link the controls that apply to them.">
        {edit && <>
          <Form title="Register system" fields={[field("name", "System name")]} busy={write.isPending}
            submit={(form) => write.mutate({ path: "/compliance/systems", body: Object.fromEntries(form) })} />
          <Form title="Link control to system" fields={[options("control_id", "Control", controls, "label"), options("system_id", "System", data.systems, "name")]}
            busy={write.isPending} submit={(form) => write.mutate({ path: "/compliance/control-systems", body: Object.fromEntries(form) })} />
        </>}
        <Table rows={data.systems} columns={[
          { key: "name", label: "System" },
          { key: "controls", label: "Linked controls", render: (row) =>
            data.control_systems.filter((link) => link.system_id === row.id).map((link) => link.control_code).join(", ") || "—" },
        ]} />
      </Panel>
      {panels.map(({ key, title, create, fields, columns, action }) => <Panel key={key} title={title}>
      {edit && <Form title={create} fields={fields} busy={write.isPending} submit={(form) => {
        const body: Record<string, unknown> = Object.fromEntries(form);
        if (key === "assessments") { body.risk = Number(body.risk); body.evidence_id ||= null; }
        write.mutate({ path: "/compliance/" + key, body });
      }} />}
      <Table rows={data[key]} columns={[idColumn, ...columns]} action={key === "mappings" ?
        (row) => <Button variant="outline" onClick={() => setMappingId(row.id)}>Trace {cell(row.control_code)}</Button> :
        edit ? action : undefined} />
      {key === "mappings" && mappingId && <div className="compliance-profile">
        <h3>Mapping trace</h3>
        <Read<Trace> path={"/compliance/mappings/" + mappingId} profile={profile}>{(trace) => <MappingTrace trace={trace} />}</Read>
      </div>}
    </Panel>)}</>;
  }}</Read>;
}

function Models({ profile }: { profile: Profile }) {
  const write = useWrite(profile);
  return <Panel title="Model registry"><Message mutation={write} /><Read<Row[]> path="/models" profile={profile}>{(rows) =>
    <Table rows={rows} columns={[{ key: "name", label: "Model" }, { key: "version", label: "Version" }, badgeColumn("status", "Status"),
      { key: "card", label: "Model card", render: (row) => <details><summary>View card</summary><pre>{JSON.stringify({ card: row.card, metrics: row.metrics }, null, 2)}</pre></details> }]}
      action={profile.permissions.includes("model:write") ? (row) => ["CANDIDATE", "APPROVED"].includes(String(row.status)) &&
        <Form title="Review" busy={write.isPending} fields={[
          { name: "status", label: "Decision", values: row.status === "APPROVED" ? choice("RETIRED") : choice("APPROVED", "REJECTED") },
          field("limitations", "Limitations", "textarea"), field("mitigations", "Mitigations", "textarea"),
        ]} submit={(form) => write.mutate({ path: "/models/" + row.id + "/review", body: Object.fromEntries(form) })} /> : undefined} />}</Read></Panel>;
}

function Administration({ profile }: { profile: Profile }) {
  const write = useWrite(profile);
  return <Panel title="Workspace users"><Form title="Add user" busy={write.isPending}
    fields={[field("email", "Email", "email"), field("password", "Password (14 characters minimum)", "password"),
      { name: "role", label: "Role", values: choice(...(profile.role === "SUPER_ADMIN" ? ["BANK_ADMIN"] : []),
        "FRAUD_ANALYST", "SECURITY_ANALYST", "COMPLIANCE_OFFICER", "AUDITOR", "REGULATORY_ANALYST", "GOVERNMENT_ANALYST", "VIEWER") }]}
    submit={(form) => write.mutate({ path: "/administration/users", body: Object.fromEntries(form) })} />
    <Message mutation={write} />
    <Read<Row[]> path="/administration/users" profile={profile}>{(rows) =>
      <Table rows={rows} columns={[{ key: "email", label: "Email" }, { key: "role", label: "Role" }, { key: "active", label: "Active" },
        { key: "mfa_required", label: "MFA required" }]}
        action={(row) => row.id !== profile.id && row.role !== "SUPER_ADMIN" && (row.role !== "BANK_ADMIN" || profile.role === "SUPER_ADMIN") &&
          <Button variant="outline" disabled={write.isPending} onClick={() => write.mutate({
            path: "/administration/users/" + row.id, method: "PATCH", body: { active: !row.active },
          })}>{row.active ? "Deactivate" : "Activate"}</Button>} />}</Read>
  </Panel>;
}

function Alerts({ profile }: { profile: Profile }) {
  const write = useWrite(profile);
  return <Panel title="Alert queue"><Message mutation={write} /><Read<Row[]> path="/alerts" profile={profile}>{(rows) =>
    <Table rows={rows} columns={[idColumn, { key: "message", label: "Alert" }, badgeColumn("severity", "Severity"),
      { key: "acknowledged", label: "Acknowledged" }, dated("created_at", "Detected (IST)")]}
      action={profile.permissions.includes("alerts:write") ? (row) => !row.acknowledged &&
        <Button variant="outline" disabled={write.isPending} onClick={() => write.mutate({ path: "/alerts/" + row.id + "/acknowledge" })}>Acknowledge</Button> : undefined} />}</Read></Panel>;
}

function Reports({ profile }: { profile: Profile }) {
  return <Panel title="Portfolio summary"><Read<{ scores: Record<string, number | null>; counts: Record<string, number>; as_of: string }> path="/reports/summary" profile={profile}>{(data) => <>
    <div className="result"><dl className="summary-list">{Object.entries({ ...data.scores, ...data.counts }).map(([name, value]) =>
      <div key={name}><dt className="capitalize">{name.replaceAll("_", " ")}</dt><dd>{value ?? "—"}</dd></div>)}</dl></div>
    <div className="section-actions"><Button variant="outline" onClick={() => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const link = document.createElement("a"); link.href = url; link.download = "finshield-risk-summary.json"; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }}><ArrowDownToLine size={16} /> Download JSON</Button></div>
  </>}</Read></Panel>;
}

function NetworkWorkspace({ profile }: { profile: Profile }) {
  const [days, setDays] = useState("");
  const [focused, setFocused] = useState("");
  const [signal, setSignal] = useState<NetworkSignal>();
  const query = days ? `?days=${days}` : "";
  const shared = signal?.anchor === focused && (signal.type === "shared device" || signal.type === "shared IP") ? signal.entity : undefined;
  const detailQuery = new URLSearchParams(query);
  if (shared) detailQuery.set(signal?.type === "shared device" ? "device_id" : "ip_id", shared.id);
  const detailPath = `/graph/accounts/${focused}${detailQuery.size ? `?${detailQuery}` : ""}`;
  return <Read<Network> path={`/graph${query}`} profile={profile}>{(data) => {
    const account = data.nodes.find((node) => node.id === focused);
    return <>
      <Panel title="Account relationships" description={`${data.sample_size.toLocaleString("en-IN")} transfers · ${data.components} connected component${data.components === 1 ? "" : "s"} · ${data.communities} ${data.communities === 1 ? "community" : "communities"} · ${data.projection === "neo4j" ? "Neo4j" : "Relational projection"}${data.truncated ? " · Latest 3,000 transfers" : ""}`}>
        <div className="network-toolbar">
          <div className="network-field"><label htmlFor="network-days">Transfer window</label>
            <select id="network-days" value={days} onChange={(event) => {
              setDays(event.target.value); setSignal(undefined); setFocused("");
            }}>
              <option value="">All sampled transfers</option><option value="7">Last 7 days</option>
              <option value="30">Last 30 days</option><option value="90">Last 90 days</option>
            </select></div>
          <div className="network-field"><label htmlFor="network-focus">Focus account</label>
            <select id="network-focus" value={focused} onChange={(event) => setFocused(event.target.value)}>
              <option value="">Network overview</option>
              {focused && !account && <option value={focused}>{signal?.anchor === focused ? signal.anchor_label : "Selected account"}</option>}
              {data.nodes.map((node) => <option key={node.id} value={node.id}>{node.label}</option>)}
            </select></div>
          {focused && <Button variant="outline" onClick={() => setFocused("")}>Back to overview</Button>}
        </div>
        {focused ? <Read<AccountGraph> path={detailPath} profile={profile}>{(details) => <>
          <div className="network-account-summary" aria-label="Focused account metrics">
            <span>{details.sample_size} related transfers{details.truncated ? " · Latest activity" : ""}</span>
            {shared && <span>Shared entity <strong>{shared.label}</strong></span>}
            {account && <><span>Degree centrality <strong>{account.centrality.toFixed(3)}</strong></span>
              <span><strong>{account.in_degree}</strong> inbound · <strong>{account.out_degree}</strong> outbound counterparties</span></>}
          </div>
          <EntityDiagram key={detailPath} data={details} onFocus={setFocused} />
        </>}</Read> : data.nodes.length ? <NetworkDiagram data={data} signal={signal} onFocus={setFocused} /> : <Empty>No relationships found.</Empty>}
      </Panel>
      <Panel title="Detected patterns"><PatternList key={days} data={data} signal={signal} onSelect={(item) => {
        setSignal(item); if (item) setFocused("");
      }} onFocus={setFocused} /></Panel>
    </>;
  }}</Read>;
}

function Module({ slug, profile }: { slug: string; profile: Profile }) {
  switch (slug) {
    case "fraud": return <ScoreExplorer key="fraud" profile={profile} fraud />;
    case "cyber": return <><CyberAssets profile={profile} /><ScoreExplorer key="cyber" profile={profile} fraud={false} /></>;
    case "investigations": return <Investigation profile={profile} />;
    case "regulatory": return <Regulatory profile={profile} />;
    case "compliance": return <Compliance profile={profile} />;
    case "alerts": return <Alerts profile={profile} />;
    case "models": return <Models profile={profile} />;
    case "administration": return <Administration profile={profile} />;
    case "reports": return <Reports profile={profile} />;
    case "audit": return <Panel title="Activity ledger"><Read<Row[]> path="/audit" profile={profile}>{(rows) =>
      <Table rows={rows} columns={[dated("created_at", "Time (IST)"), { key: "action", label: "Action" }, badgeColumn("outcome", "Outcome"),
        { key: "actor_id", label: "Actor ID" }, { key: "subject_id", label: "Subject ID" }]} />}</Read></Panel>;
    case "governance": return <Panel title="Model review history"><Read<Row[]> path="/governance/assessments" profile={profile}>{(rows) =>
      <Table rows={rows} columns={[{ key: "version_id", label: "Model version ID" }, badgeColumn("status", "Decision"),
        { key: "limitations", label: "Limitations" }, { key: "mitigations", label: "Mitigations" }, dated("created_at", "Reviewed (IST)")]} />}</Read></Panel>;
    case "networks": return <NetworkWorkspace profile={profile} />;
    default: return null;
  }
}

export function Section({ slug, title, profile }: { slug: string; title: string; profile: Profile }) {
  return <><div className="page-heading"><div><h1>{title}</h1><p>{descriptions[slug]}</p></div></div>
    <div className="module-stack"><Module key={slug} slug={slug} profile={profile} /></div></>;
}
