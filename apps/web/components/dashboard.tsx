"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, BellRing, CalendarDays, ClipboardCheck,
  Fingerprint, GitFork, ListFilter, ScanSearch, Shield, ShieldCheck,
} from "lucide-react";
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api, type Profile } from "@/lib/api";
import { Button } from "@/components/ui/button";

type Domain = "overall" | "fraud" | "cyber" | "compliance";
type Point = { date: string; overall: number | null; fraud: number | null; cyber: number | null };
type DashboardData = {
  scores: Record<Domain, number | null>;
  counts: { suspicious_transactions: number; active_investigations: number; critical_alerts: number };
  trend: Point[];
  recent: { id: string; title: string; severity: string; state: string; created_at: string; domain: string }[];
  networks: { label: string; counterparties: number; transfers: number }[];
  as_of: string;
};

const scoreCards = [
  { domain: "overall", name: "Overall Risk Score", caption: "Composite across scored domains", icon: Activity, color: "blue" },
  { domain: "fraud", name: "Fraud Risk", caption: "Mean transaction risk", icon: Fingerprint, color: "gold" },
  { domain: "cyber", name: "Cyber Risk", caption: "Mean security event risk", icon: ShieldCheck, color: "violet" },
  { domain: "compliance", name: "Compliance Risk", caption: "Latest control assessments", icon: ClipboardCheck, color: "green" },
] as const;

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function Badge({ value }: { value: string }) {
  return <span className={"pill " + value.toLowerCase()}>{value.replaceAll("_", " ")}</span>;
}

function dateLabel(value: string, style: "short" | "full" = "short") {
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric", month: "short", ...(style === "full" ? { year: "numeric" } : {}), timeZone: "UTC",
  }).format(new Date(value));
}

function RiskTrend({ data }: { data: Point[] }) {
  const [period, setPeriod] = useState(14);
  const [series, setSeries] = useState<"overall" | "fraud" | "cyber">("overall");
  const periods = { overall: "Overall", fraud: "Fraud", cyber: "Cyber" };
  const subset = data.slice(-period);
  return <section className="panel trend">
    <div className="panel-head"><div><h2>Risk Trend</h2><p>Daily average risk scores</p></div>
      <label className="small-select"><ListFilter size={15} /><select aria-label="Trend period" value={period}
        onChange={(event) => setPeriod(Number(event.target.value))}><option value={7}>Last 7 days</option><option value={14}>Last 14 days</option></select></label></div>
    <div className="chart-tabs" aria-label="Risk series">{Object.entries(periods).map(([key, label]) =>
      <button type="button" key={key} aria-pressed={series === key} onClick={() => setSeries(key as keyof typeof periods)}
        className={series === key ? "chart-tab current" : "chart-tab"}>{label}</button>)}</div>
    {subset.some((point) => point[series] !== null) ?
      <div className="chart" aria-label={periods[series] + " risk score history"}>
        <ResponsiveContainer width="100%" height={252} initialDimension={{ width: 520, height: 252 }}>
          <AreaChart data={subset} margin={{ top: 14, right: 16, left: -20, bottom: 6 }}>
            <defs><linearGradient id="risk-fill" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#4973d7" stopOpacity={0.25} /><stop offset="100%" stopColor="#4973d7" stopOpacity={0.015} />
            </linearGradient></defs>
            <CartesianGrid strokeDasharray="4 5" vertical={false} stroke="#e2e7ef" />
            <XAxis dataKey="date" tickFormatter={(value) => dateLabel(String(value))} minTickGap={20} tick={{ fill: "#62738a", fontSize: 11 }}
              axisLine={false} tickLine={false} />
            <YAxis domain={[0, 100]} ticks={[0, 25, 50, 75, 100]} tick={{ fill: "#62738a", fontSize: 11 }}
              axisLine={false} tickLine={false} />
            <Tooltip labelFormatter={(label) => dateLabel(String(label), "full")} formatter={(score) => [score, periods[series]]}
              contentStyle={{ border: "1px solid #e1e8f0", borderRadius: 10 }} />
            <Area type="monotone" dataKey={series} name={periods[series]} stroke="#3863cb" fill="url(#risk-fill)"
              strokeWidth={2.5} activeDot={{ r: 5 }} isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div> : <Empty>No scores in this period.</Empty>}
    <p className="chart-caption"><span className="chart-dot" />{periods[series]} risk · 0–100 scale</p>
  </section>;
}

export function Dashboard({ profile }: { profile: Profile }) {
  const { data, error, isPending, refetch } = useQuery({ queryKey: ["dashboard", profile.org_id], queryFn: () => api<DashboardData>("/dashboard") });
  if (isPending) return <Empty>Loading risk overview…</Empty>;
  if (error || !data) return <Empty><p role="alert">{error?.message || "Risk overview is unavailable"}</p>
    <Button onClick={() => refetch()}>Retry</Button></Empty>;
  const stats = [
    { icon: Fingerprint, key: "suspicious_transactions", label: "Suspicious Transactions", color: "gold", href: "/fraud", permission: "fraud:read" },
    { icon: ScanSearch, key: "active_investigations", label: "Active Investigations", color: "blue", href: "/investigations", permission: "investigation:read" },
    { icon: BellRing, key: "critical_alerts", label: "Critical Alerts", color: "red", href: "/alerts", permission: "alerts:read" },
  ] as const;
  return <>
    <div className="page-heading">
      <div><p className="eyebrow"><span className="status-dot" /> Risk monitoring</p><h1>Risk Overview</h1>
        <p>Monitor fraud, cyber risk, and compliance across your workspace.</p></div>
      <div className="as-of"><CalendarDays size={16} /><span>{dateLabel(data.as_of, "full")}</span></div>
    </div>
    <div className="score-grid">
      {scoreCards.map(({ domain, name, caption, icon: Icon, color }) => {
        const score = data.scores[domain];
        return <section key={domain} className={domain === "overall" ? "panel score-card primary-score" : "panel score-card"}>
          <div className="score-head"><span>{name}</span><div className={"metric-icon " + color}><Icon size={17} /></div></div>
          <div className="score-number">{score ?? "—"}<span>/ 100</span></div>
          <div className="score-bar" aria-hidden="true"><div className={color} style={{ width: (score ?? 0) + "%" }} /></div>
          <p>{caption}</p>
        </section>;
      })}
    </div>
    <div className="stats-grid">
      {stats.map(({ icon: Icon, key, label, href, permission, color }) => <div className="panel stat-card" key={key}>
        <div className={"metric-icon " + color}><Icon size={18} /></div><div className="stat-copy"><span>{label}</span>
          <strong>{data.counts[key].toLocaleString("en-IN")}</strong></div>
        {profile.permissions.includes(permission) && <Link href={href} title={label} aria-label={label} className="metric-link"><ArrowUpRight size={17} /></Link>}
      </div>)}
    </div>
    <div className="dashboard-columns">
      <RiskTrend data={data.trend} />
      <section className="panel top-networks"><div className="panel-head"><div><h2>Top Risk Networks</h2><p>Accounts ranked by incoming counterparties</p></div><div className="metric-icon blue"><GitFork size={17} /></div></div>
        {data.networks.length ? <ol className="network-list">{data.networks.map((row) => <li key={row.label}>
          <span className="network-icon"><GitFork size={15} /></span><div><strong>{row.label}</strong>
            <small>{row.counterparties} counterparties</small></div><span className="transfers"><ArrowDownRight size={14} /> {row.transfers}</span>
        </li>)}</ol> : <Empty>No recent transfer networks.</Empty>}
        {profile.permissions.includes("graph:read") && <Link className="text-link" href="/networks">Explore networks <ArrowRight size={14} /></Link>}
      </section>
    </div>
    <section className="panel"><div className="panel-head"><div><h2>Recent Incidents</h2><p>Latest events flagged by the risk engines</p></div>
      {profile.permissions.includes("investigation:read") && <Button variant="outline" asChild><Link href="/investigations">View investigations <ArrowRight size={15} /></Link></Button>}</div>
      {data.recent.length ? <div className="table-scroll"><table><thead><tr><th>Incident</th><th>Domain</th><th>Severity</th><th>Status</th><th>Detected</th></tr></thead>
        <tbody>{data.recent.map((row) => <tr key={row.id}><td><span className="cell-icon"><Shield size={15} /></span>{row.title}</td>
          <td className="capitalize">{row.domain}</td><td><Badge value={row.severity} /></td><td><Badge value={row.state} /></td>
          <td>{dateLabel(row.created_at, "full")}</td></tr>)}</tbody></table></div> : <Empty>No incidents have been detected.</Empty>}
    </section>
  </>;
}
