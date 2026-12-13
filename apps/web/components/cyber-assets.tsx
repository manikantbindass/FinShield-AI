"use client";

import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, ExternalLink, Plus } from "lucide-react";
import { api, type Profile } from "@/lib/api";
import { Badge, Empty } from "@/components/dashboard";
import { Button } from "@/components/ui/button";

const assetTypes: Record<string, string> = {
  API: "API", SERVER: "Server", DATABASE: "Database", PAYMENT_GATEWAY: "Payment Gateway",
  MOBILE_APPLICATION: "Mobile Application", INTERNET_BANKING: "Internet Banking",
  IDENTITY_PROVIDER: "Identity Provider", CLOUD_SERVICE: "Cloud Service",
  KUBERNETES_CLUSTER: "Kubernetes Cluster", THIRD_PARTY_SERVICE: "Third-Party Service",
};
const signals = [
  ["asset_criticality", "Asset criticality", 100],
  ["exploitability", "Exploitability", 100],
  ["exposure", "Exposure", 100],
  ["patch_age_days", "Patch age in days", 36500],
  ["incident_history", "Incidents in 12 months", 1000000],
  ["dependency_risk", "Dependency risk", 100],
  ["business_impact", "Business impact", 100],
] as const;

type Asset = {
  id: string; name: string; asset_type: string; risk_score: number | null; risk_level: string | null;
};
type Assessment = {
  id: string; created_at: string; risk_score: number; risk_level: string; evidence_reference: string;
  factors: { key: string; label: string; value: number; cap: number; weight: number; contribution: number }[];
  nvd: { cve_id: string; url: string; cvss_version: string; base_score: number; source: string; retrieved_at: string } | null;
};

function assessmentDate(value: string) {
  const utc = /(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? value : value + "Z";
  return new Date(utc).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "medium", timeZone: "Asia/Kolkata" });
}

function Breakdown({ assessment }: { assessment: Assessment }) {
  const { nvd, risk_score, risk_level, factors } = assessment;
  return <article className="asset-result" aria-label="Cyber risk breakdown">
    <div className="asset-total">
      <div><h4>Cyber Risk Score</h4><strong>{risk_score}</strong> / 100</div>
      <Badge value={risk_level} />
    </div>
    <p className="subtle">Each input contributes up to its weight. The total rounds to the nearest point.</p>
    <div className="table-scroll"><table>
      <thead><tr><th>Factor</th><th>Input / cap</th><th>Points / weight</th></tr></thead>
      <tbody>{factors.map((factor) => <tr key={factor.key}>
        <td>{factor.label}</td><td>{factor.value} / {factor.cap}</td>
        <td><div className="factor-points">{factor.contribution} / {factor.weight}
          <meter min={0} max={factor.weight} value={factor.contribution} aria-label={factor.label + " points"} />
        </div></td>
      </tr>)}</tbody>
    </table></div>
    <p>Evidence · {assessment.evidence_reference}</p>
    {nvd ? <p><a href={nvd.url} target="_blank" rel="noreferrer">{nvd.cve_id} <ExternalLink size={13} /></a>
      {" · "}CVSS {nvd.cvss_version} · {nvd.base_score}/10 · {nvd.source}<br />
      NVD retrieved {assessmentDate(nvd.retrieved_at)} IST</p> : <p>Severity source · Internal assessment</p>}
  </article>;
}

function AssetReview({ asset, profile, onSubmit }: { asset: Asset; profile: Profile; onSubmit: () => void }) {
  const [selected, setSelected] = useState("");
  const [publicSource, setPublicSource] = useState(false);
  const [editing, setEditing] = useState(false);
  const client = useQueryClient();
  const path = "/cyber/assets/" + asset.id + "/assessments";
  const queryKey = ["data", profile.org_id, path];
  const history = useQuery({ queryKey, queryFn: () => api<Assessment[]>(path) });
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => api<Assessment>(path, { method: "POST", body, profile }),
    onSuccess: (result) => {
      client.setQueryData<Assessment[]>(queryKey, (previous) => [result, ...(previous ?? []).filter((row) => row.id !== result.id)].slice(0, 100));
      setSelected(result.id);
      setEditing(false);
      void client.invalidateQueries({ queryKey: ["data", profile.org_id, "/cyber/assets"] });
    },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body: Record<string, unknown> = { evidence_reference: form.get("evidence_reference") };
    for (const [name] of signals) body[name] = Number(form.get(name));
    if (publicSource) body.cve_id = String(form.get("cve_id")).trim().toUpperCase();
    else body.vulnerability_severity = Number(form.get("vulnerability_severity"));
    onSubmit();
    save.mutate(body);
  }
  const current = history.data?.find((row) => row.id === selected) ?? history.data?.[0];
  const canAssess = profile.permissions.includes("cyber:score");
  return <section className="asset-review">
    <div className="asset-heading"><div><p className="subtle">{assetTypes[asset.asset_type]}</p><h3>{asset.name}</h3></div>
      {canAssess && current && <Button variant="outline" disabled={save.isPending} onClick={() => {
        setEditing(!editing); save.reset();
      }}>{editing ? "Cancel" : "New assessment"}</Button>}
    </div>
    {history.isPending ? <Empty>Loading assessments…</Empty> : history.error ?
      <p role="alert" className="notice error">{history.error.message}</p> :
      canAssess && (editing || !current) ? <form className="asset-inputs" onSubmit={submit}>
        <p className="subtle">Rate each factor from 0 to 100, where 100 is highest risk. Enter patch age and incident count in their own units.</p>
        <div className="inline-form">{signals.map(([name, label, max]) => <label key={name}>{label}
          <input name={name} type="number" min="0" max={max} placeholder={max === 100 ? "0–100" : undefined} required />
        </label>)}</div>
        <div className="inline-form">
          <label>Severity source<select value={publicSource ? "nvd" : "internal"} onChange={(event) => setPublicSource(event.target.value === "nvd")}>
            <option value="internal">Internal assessment</option><option value="nvd">NVD public record</option>
          </select></label>
          {publicSource ? <label>CVE ID<input name="cve_id" autoComplete="off" maxLength={28} required /></label> :
            <label>Vulnerability severity<input name="vulnerability_severity" type="number" min="0" max="10" step="0.1" placeholder="0–10" required /></label>}
        </div>
        {publicSource && <p className="subtle">Confirm the finding applies to this asset. Only the CVE ID is sent to NVD. This product uses data from the NVD API but is not endorsed or certified by the NVD.</p>}
        <label>Evidence reference<input name="evidence_reference" placeholder="Assessment or review record ID" minLength={3} maxLength={256} required /></label>
        {save.error && <p role="alert" className="notice error">{save.error.message}</p>}
        <Button disabled={save.isPending}>{save.isPending ? "Calculating…" : "Calculate and save"}</Button>
      </form> : current ? <>
        <label className="assessment-choice">Assessment history (IST)
          <select value={current.id} onChange={(event) => setSelected(event.target.value)}>
            {history.data.map((row) => <option key={row.id} value={row.id}>{assessmentDate(row.created_at)} · {row.risk_score}/100</option>)}
          </select>
        </label>
        <Breakdown assessment={current} />
      </> : <Empty>Awaiting a documented assessment.</Empty>}
  </section>;
}

export function CyberAssets({ profile }: { profile: Profile }) {
  const path = "/cyber/assets";
  const client = useQueryClient();
  const queryKey = ["data", profile.org_id, path];
  const [focus, setFocus] = useState("");
  const [registering, setRegistering] = useState(false);
  const inventory = useQuery({ queryKey, queryFn: () => api<Asset[]>(path) });
  const register = useMutation({
    mutationFn: (body: FormData) => api<{ id: string }>(path, { method: "POST", body: Object.fromEntries(body), profile }),
    onSuccess: async (result) => {
      await client.invalidateQueries({ queryKey });
      setFocus(result.id);
      setRegistering(false);
    },
  });
  const assets = inventory.data ?? [];
  const current = assets.find((item) => item.id === focus) ?? assets[0];
  return <section className="panel asset-panel">
    <div className="panel-head"><div><h2>Asset risk</h2>
      <p>{assets.filter((item) => item.risk_score !== null).length} of {assets.length} assets assessed</p></div>
      {profile.permissions.includes("cyber:score") && <Button variant="outline" disabled={register.isPending}
        onClick={() => { setRegistering(!registering); register.reset(); }}>
        {!registering && <Plus size={15} />}{registering ? "Cancel" : "Register asset"}
      </Button>}
    </div>
    {registering && <form className="inline-form register-asset" onSubmit={(event) => {
      event.preventDefault(); register.mutate(new FormData(event.currentTarget));
    }}>
      <label>Asset name<input name="name" required minLength={2} maxLength={120} /></label>
      <label>Asset type<select name="asset_type" required>
        {Object.entries(assetTypes).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
      </select></label>
      <Button disabled={register.isPending}>Save asset</Button>
      {register.error && <p className="notice error" role="alert">{register.error.message}</p>}
    </form>}
    {inventory.isPending ? <Empty>Loading assets…</Empty> : inventory.error ? <p role="alert" className="notice error">{inventory.error.message}</p> :
      current ? <div className="asset-layout">
        <div className="asset-list" role="group" aria-label="Asset inventory">{assets.map((item) =>
          <button key={item.id} aria-pressed={item.id === current.id} onClick={() => setFocus(item.id)}>
            <span>{item.name}<small>{assetTypes[item.asset_type]}</small></span>
            {item.risk_level ? <span>{item.risk_score} <Badge value={item.risk_level} /></span> : <small>Unassessed</small>}
            <ChevronRight size={15} />
          </button>)}</div>
        <AssetReview key={current.id} asset={current} profile={profile} onSubmit={() => setFocus(current.id)} />
      </div> : <Empty>Register an asset to begin a risk assessment.</Empty>}
  </section>;
}
