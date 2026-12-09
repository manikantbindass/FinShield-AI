"use client";

import Link from "next/link";
import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, BellRing, CalendarDays, ClipboardCheck,
  Fingerprint, GitFork, ScanSearch, Shield, ShieldCheck,
} from "lucide-react";
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api, type Profile } from "@/lib/api";
import { Button } from "@/components/ui/button";

type Domain = "overall" | "fraud" | "cyber" | "compliance";
type Series = Exclude<Domain, "compliance">;
type Point = { date: string } & Record<Series, number | null>;
type DashboardData = {
  scores: Record<Domain, number | null>;
  counts: { suspicious_transactions: number; active_investigations: number; critical_alerts: number };
  trend: Point[];
  recent: { id: string; title: string; severity: string; state: string; created_at: string; domain: string }[];
  networks: { label: string; counterparties: number; transfers: number }[];
  as_of: string;
};

const scoreCards = [
  { domain: "overall", name: "Overall Risk Score", caption: "Across scored domains", icon: Activity, color: "navy" },
  { domain: "fraud", name: "Fraud Risk", caption: "Mean transaction risk", icon: Fingerprint, color: "gold" },
  { domain: "cyber", name: "Cyber Risk", caption: "Mean security event risk", icon: ShieldCheck, color: "blue" },
  { domain: "compliance", name: "Compliance Risk", caption: "Latest control assessments", icon: ClipboardCheck, color: "slate" },
] as const;

const stats = [
  { icon: Fingerprint, key: "suspicious_transactions", label: "Suspicious Transactions", color: "gold", href: "/fraud", permission: "fraud:read" },
  { icon: ScanSearch, key: "active_investigations", label: "Active Investigations", color: "blue", href: "/investigations", permission: "investigation:read" },
  { icon: BellRing, key: "critical_alerts", label: "Critical Alerts", color: "red", href: "/alerts", permission: "alerts:read" },
] as const;

const series = {
  overall: { title: "Risk Trend", label: "Overall risk", color: "#3e6393" },
  fraud: { title: "Fraud Trend", label: "Fraud risk", color: "#9b6b27" },
  cyber: { title: "Cyber Trend", label: "Cyber risk", color: "#427481" },
};

const number = new Intl.NumberFormat("en-IN");
const shortDate = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });
const fullDate = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function Badge({ value }: { value: string }) {
  return <span className={"pill " + value.toLowerCase()}>{value.replaceAll("_", " ")}</span>;
}

function ScoreCards({ scores }: { scores: DashboardData["scores"] }) {
  return <div className="score-grid">
    {scoreCards.map(({ domain, name, caption, icon: Icon, color }) => {
      const score = scores[domain];
      return <section key={domain} aria-labelledby={"score-" + domain} className={"panel score-card tone-" + color}>
        <div className="score-head">
          <h2 id={"score-" + domain}>{name}</h2>
          <span className="metric-icon"><Icon size={17} aria-hidden="true" /></span>
        </div>
        <div className="score-number">{score ?? "—"}{score !== null && <span>/ 100</span>}</div>
        <div className="score-bar" aria-hidden="true"><div style={{ width: (score ?? 0) + "%" }} /></div>
        <p>{caption}</p>
      </section>;
    })}
  </div>;
}

function Triage({ counts, permissions }: { counts: DashboardData["counts"]; permissions: string[] }) {
  return <section className="panel triage" aria-label="Triage counts">
    {stats.map(({ icon: Icon, key, label, href, permission, color }) => {
      const content = <>
        <span className="metric-icon"><Icon size={17} aria-hidden="true" /></span>
        <span className="triage-copy"><span>{label}</span><strong>{number.format(counts[key])}</strong></span>
      </>;
      const className = "triage-item tone-" + color;
      return permissions.includes(permission)
        ? <Link className={className} href={href} key={key}>
          {content}<ArrowUpRight size={16} className="triage-arrow" aria-hidden="true" />
        </Link>
        : <div className={className} key={key}>{content}</div>;
    })}
  </section>;
}

function TrendChart({ domain, points, period, onPeriodChange }: {
  domain: Series;
  points: Point[];
  period: number;
  onPeriodChange?: (period: number) => void;
}) {
  const compact = domain !== "overall";
  const gradient = useId();
  const heading = useId();
  const { title, label, color } = series[domain];
  return <section className={compact ? "panel trend-card trend-compact" : "panel trend-card trend-main"} aria-labelledby={heading}>
    <div className="panel-head">
      <div>
        <h2 id={heading}>{title}</h2>
        {!compact && <p>Daily portfolio risk on a 0–100 scale</p>}
      </div>
      {onPeriodChange && <label className="period-select">
        <CalendarDays size={15} aria-hidden="true" />
        <select aria-label="Trend period" value={period} onChange={(event) => onPeriodChange(Number(event.target.value))}>
          <option value={7}>Last 7 days</option>
          <option value={14}>Last 14 days</option>
        </select>
      </label>}
    </div>
    {points.some((point) => point[domain] !== null) ? <div className="trend-plot">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}
        initialDimension={{ width: compact ? 320 : 560, height: compact ? 96 : 250 }}>
        <AreaChart data={points} accessibilityLayer title={title} desc={`Daily ${label.toLowerCase()} scores from 0 to 100`}
          margin={{ top: 4, right: 14, left: 0, bottom: 0 }}>
          <defs>
            <linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity={compact ? 0.13 : 0.23} />
              <stop offset="100%" stopColor={color} stopOpacity={0.015} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 4" vertical={false} stroke="#e2e6e9" />
          <XAxis dataKey="date" tickFormatter={(value) => shortDate.format(new Date(value))}
            interval="preserveStartEnd" minTickGap={compact ? 48 : 28} tickMargin={7}
            height={25} tick={{ fill: "#596678", fontSize: 10 }} axisLine={false} tickLine={false} />
          <YAxis width={34} domain={[0, 100]} ticks={compact ? [0, 50, 100] : [0, 25, 50, 75, 100]}
            tick={{ fill: "#596678", fontSize: 10 }} axisLine={false} tickLine={false} />
          <Tooltip labelFormatter={(value) => fullDate.format(new Date(String(value)))}
            contentStyle={{ border: "1px solid #dfe4e8", borderRadius: 8, fontSize: 12 }} />
          <Area type="linear" dataKey={domain} name={label} stroke={color} fill={`url(#${gradient})`}
            strokeWidth={compact ? 2 : 2.5} activeDot={{ r: 4 }} isAnimationActive={false} />
        </AreaChart>
      </ResponsiveContainer>
    </div> : <Empty>No scores in this period.</Empty>}
    {!compact && <div className="trend-legend"><span style={{ background: color }} />{label}</div>}
  </section>;
}

function Trends({ data }: { data: Point[] }) {
  const [period, setPeriod] = useState(14);
  const points = data.slice(-period);
  return <div className="dashboard-trends">
    <TrendChart domain="overall" points={points} period={period} onPeriodChange={setPeriod} />
    <div className="trend-side">
      <TrendChart domain="fraud" points={points} period={period} />
      <TrendChart domain="cyber" points={points} period={period} />
    </div>
  </div>;
}

function TopNetworks({ rows, canExplore }: { rows: DashboardData["networks"]; canExplore: boolean }) {
  return <section className="panel dashboard-table" aria-labelledby="top-networks">
    <div className="panel-head">
      <div><h2 id="top-networks">Top Risk Networks</h2><p>Ranked by incoming counterparties</p></div>
      {canExplore && <Button variant="outline" asChild><Link href="/networks" aria-label="Explore networks">
        Explore<ArrowUpRight size={15} aria-hidden="true" />
      </Link></Button>}
    </div>
    {rows.length ? <table className="network-table">
      <thead><tr><th scope="col">Account</th><th scope="col">Counterparties</th><th scope="col">Transfers</th></tr></thead>
      <tbody>{rows.map((row) => <tr key={row.label}>
        <th scope="row"><span className="network-icon"><GitFork size={14} aria-hidden="true" /></span>{row.label}</th>
        <td>{number.format(row.counterparties)}</td>
        <td><span className="transfer-count"><ArrowDownRight size={13} aria-hidden="true" />{number.format(row.transfers)}</span></td>
      </tr>)}</tbody>
    </table> : <Empty>No recent transfer networks.</Empty>}
  </section>;
}

function RecentIncidents({ rows, canReview }: { rows: DashboardData["recent"]; canReview: boolean }) {
  return <section className="panel dashboard-table" aria-labelledby="recent-incidents">
    <div className="panel-head">
      <div><h2 id="recent-incidents">Recent Incidents</h2><p>Latest events flagged by the risk engines</p></div>
      {canReview && <Button variant="outline" asChild><Link href="/investigations">
        Investigations<ArrowRight size={15} aria-hidden="true" />
      </Link></Button>}
    </div>
    {rows.length ? <div className="table-scroll incidents-scroll" role="region" aria-label="Incident details" tabIndex={0}>
      <table>
        <thead><tr><th scope="col">Incident</th><th scope="col">Severity</th><th scope="col">Status</th><th scope="col">Detected</th></tr></thead>
        <tbody>{rows.map((row) => <tr key={row.id}>
          <th scope="row"><div className="incident-name"><span className="cell-icon"><Shield size={14} aria-hidden="true" /></span>
            <span>{row.title}<small className="capitalize">{row.domain}</small></span>
          </div></th>
          <td><Badge value={row.severity} /></td>
          <td><Badge value={row.state} /></td>
          <td><time dateTime={row.created_at}>{shortDate.format(new Date(row.created_at))}</time></td>
        </tr>)}</tbody>
      </table>
    </div> : <Empty>No incidents have been detected.</Empty>}
  </section>;
}

export function Dashboard({ profile }: { profile: Profile }) {
  const { data, error, isPending, refetch } = useQuery({ queryKey: ["dashboard", profile.org_id], queryFn: () => api<DashboardData>("/dashboard") });

  return <div className="dashboard">
    <header className="dashboard-hero">
      <div className="hero-content">
        <h1>Risk Overview</h1>
        <p>Portfolio risk across fraud, cybersecurity, and compliance</p>
        {data && <div className="as-of"><CalendarDays size={15} aria-hidden="true" />
          <span>As of <time dateTime={data.as_of}>{fullDate.format(new Date(data.as_of))}</time></span>
        </div>}
      </div>
    </header>
    {isPending ? <div className="panel" role="status"><Empty>Loading dashboard data…</Empty></div>
      : error || !data ? <div className="panel"><Empty><p role="alert">{error?.message || "Risk overview is unavailable"}</p>
        <Button onClick={() => refetch()}>Retry</Button></Empty></div>
        : <>
          <ScoreCards scores={data.scores} />
          <Triage counts={data.counts} permissions={profile.permissions} />
          <Trends data={data.trend} />
          <div className="dashboard-records">
            <RecentIncidents rows={data.recent} canReview={profile.permissions.includes("investigation:read")} />
            <TopNetworks rows={data.networks} canExplore={profile.permissions.includes("graph:read")} />
          </div>
        </>}
  </div>;
}
