"use client";

import { useMemo, useState } from "react";
import { Background, Controls, MarkerType, Position, ReactFlow, type Edge, type Node } from "@xyflow/react";
import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import "@xyflow/react/dist/style.css";

export type NetworkSignal = {
  type: string;
  nodes: string[];
  account_count: number;
  anchor: string;
  anchor_label: string;
  entity?: { id: string; label: string };
  transaction_ids?: string[];
  elapsed_seconds?: number;
  community?: number;
  patterns?: string[];
};

export type Network = {
  projection: string;
  sample_size: number;
  components: number;
  communities: number;
  truncated: boolean;
  cycles_truncated: boolean;
  signal_counts: Record<string, number>;
  nodes: { id: string; label: string; centrality: number; flagged: boolean; community: number; component: number;
    in_degree: number; out_degree: number }[];
  edges: { source: string; target: string; count: number }[];
  signals: NetworkSignal[];
};

const entityTypes = {
  account: "Account", customer: "Customer", transaction: "Transfer", beneficiary: "Beneficiary",
  device: "Device", ip_address: "IP address", merchant: "Merchant",
};
const relations = {
  OWNS: "Owns", SENT: "Sent", PAID: "Paid", CREDITS: "Credits", USED: "Used device",
  CONNECTED_FROM: "Connected from", SHOPS_AT: "Shopped at",
};
type Entity = { id: string; type: keyof typeof entityTypes; reference: string; label: string; occurred_at?: string };
export type AccountGraph = {
  root: string;
  sample_size: number;
  truncated: boolean;
  nodes: Entity[];
  edges: { id: string; source: string; target: string; relation: keyof typeof relations }[];
};

const arrow = { type: MarkerType.ArrowClosed, color: "#657c98", width: 17, height: 17 };

function Canvas({ name, nodes, edges, onChoose, initialNodes }: {
  name: string; nodes: Node[]; edges: Edge[]; onChoose: (id: string) => void; initialNodes?: { id: string }[];
}) {
  return <div className="network-canvas" role="region" aria-label={name}>
    <ReactFlow nodes={nodes} edges={edges} fitView fitViewOptions={{ padding: 0.2, maxZoom: 1.1, nodes: initialNodes }}
      onNodeClick={(_, node) => onChoose(node.id)} nodesDraggable={false} nodesConnectable={false}
      edgesFocusable={false} minZoom={0.15} maxZoom={1.65}>
      <Background gap={23} color="#cbd6e4" /><Controls showInteractive={false} />
    </ReactFlow>
  </div>;
}

export function NetworkDiagram({ data, signal, onFocus }: { data: Network; signal?: NetworkSignal; onFocus: (id: string) => void }) {
  const { nodes, edges } = useMemo(() => {
    const ordered = [...data.nodes].sort((a, b) => a.component - b.component || a.community - b.community);
    const columns = Math.min(6, Math.ceil(Math.sqrt(ordered.length)));
    const highlighted = new Set(signal?.nodes);
    return {
      nodes: ordered.map((node, index): Node => ({
        id: node.id, data: { label: <><b>{node.label}</b><small>Component {node.component} · Community {node.community}</small></> },
        position: { x: index % columns * 207, y: Math.floor(index / columns) * 105 },
        sourcePosition: Position.Right, targetPosition: Position.Left,
        className: `network-node ${node.flagged ? "flagged-node" : "plain-node"}${signal && !highlighted.has(node.id) ? " network-muted" : ""}`,
      })),
      edges: data.edges.map(({ source, target, count }): Edge => ({
        id: `${source}/${target}`, source, target, markerEnd: arrow, type: "simplebezier",
        label: count > 1 ? String(count) : undefined,
        style: { stroke: "#7188a3", opacity: signal && !(highlighted.has(source) && highlighted.has(target)) ? 0.15 : 0.72 },
      })),
    };
  }, [data, signal]);
  return <Canvas name="Account transfer network" nodes={nodes} edges={edges} onChoose={onFocus} />;
}

function entityPositions(data: AccountGraph) {
  const neighbors = new Map(data.nodes.map(({ id }) => [id, [] as string[]]));
  for (const { source, target } of data.edges) {
    neighbors.get(source)?.push(target);
    neighbors.get(target)?.push(source);
  }
  const distance = new Map([[data.root, 0]]);
  const queue = [data.root];
  for (const id of queue) {
    for (const neighbor of neighbors.get(id) ?? []) {
      if (distance.has(neighbor)) continue;
      distance.set(neighbor, distance.get(id)! + 1);
      queue.push(neighbor);
    }
  }
  const columns = new Map<number, Entity[]>();
  for (const node of data.nodes) {
    const column = distance.get(node.id) ?? 0;
    const group = columns.get(column) ?? [];
    group.push(node);
    columns.set(column, group);
  }
  const positions = new Map<string, { x: number; y: number }>();
  let column = 0;
  for (const [depth, group] of [...columns].sort(([a], [b]) => a - b)) {
    const groupWidth = Math.ceil(group.length / 8);
    const rowsPerColumn = Math.ceil(group.length / groupWidth);
    group.forEach(({ id }, index) => {
      const localColumn = Math.floor(index / rowsPerColumn);
      const height = Math.min(rowsPerColumn, group.length - localColumn * rowsPerColumn);
      positions.set(id, {
        x: (column + localColumn) * 204 + depth * 28,
        y: (index % rowsPerColumn - (height - 1) / 2) * 73,
      });
    });
    column += groupWidth;
  }
  return positions;
}

export function EntityDiagram({ data, onFocus }: { data: AccountGraph; onFocus: (id: string) => void }) {
  const [selection, setSelection] = useState(data.root);
  const byId = useMemo(() => new Map(data.nodes.map((node) => [node.id, node])), [data.nodes]);
  const positions = useMemo(() => entityPositions(data), [data]);
  const entity = byId.get(selection) ?? byId.get(data.root)!;
  const types = new Set(data.nodes.map((node) => node.type));
  const adjacent = data.edges.filter(({ source, target }) => source === entity.id || target === entity.id);
  const initialNodes = useMemo(() => {
    const firstHops = new Set([data.root]);
    for (const { source, target } of data.edges) {
      if (source === data.root) firstHops.add(target);
      if (target === data.root) firstHops.add(source);
    }
    return [...firstHops].map((id) => ({ id }));
  }, [data]);
  const nodes = data.nodes.map((node): Node => ({
    id: node.id,
    data: { label: <><small>{entityTypes[node.type]}</small><b title={node.label}>{node.label}</b></> },
    position: positions.get(node.id)!, sourcePosition: Position.Right, targetPosition: Position.Left,
    className: `network-node entity-${node.type}${node.id === entity.id ? " entity-selected" : ""}`,
  }));
  const edges = data.edges.map(({ id, source, target, relation }): Edge => {
    const connected = source === entity.id || target === entity.id;
    return { id, source, target, markerEnd: arrow, type: "simplebezier", label: connected ? relations[relation] : undefined,
      labelStyle: { fill: "#354963", fontSize: 11 }, labelBgPadding: [4, 2],
      style: { stroke: connected ? "#3b5878" : "#9db0c8", strokeWidth: connected ? 1.9 : 1.1 } };
  });
  return <>
    <ul className="network-legend" aria-label="Entity types">
      {[...types].map((type) => <li key={type}><span className={`entity-${type}`} />{entityTypes[type]}</li>)}
    </ul>
    <Canvas name="Account entity graph" nodes={nodes} edges={edges} onChoose={setSelection} initialNodes={initialNodes} />
    <div className="network-inspector">
      <div>
        <label htmlFor="network-inspect">Inspect entity</label>
        <select id="network-inspect" value={entity.id} onChange={(event) => setSelection(event.target.value)}>
          {data.nodes.map((node) => <option key={node.id} value={node.id}>{entityTypes[node.type]} · {node.label}</option>)}
        </select>
        <code title={entity.reference}>{entity.reference}</code>
        {entity.occurred_at && <time dateTime={entity.occurred_at}>{new Date(entity.occurred_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" })} IST</time>}
        {entity.type === "account" && entity.id !== data.root &&
          <Button variant="outline" onClick={() => onFocus(entity.reference)}>Explore {entity.label} <ArrowRight size={14} /></Button>}
      </div>
      <ul aria-label="Selected entity relationships">
        {adjacent.map(({ id, source, target, relation }) => {
          const neighbor = byId.get(source === entity.id ? target : source)!;
          return <li key={id}><span>{source === entity.id ? "Outgoing" : "Incoming"} · {relations[relation]}</span>
            <button type="button" onClick={() => setSelection(neighbor.id)}>{neighbor.label}</button></li>;
        })}
      </ul>
    </div>
  </>;
}

export function PatternList({ data, signal, onSelect, onFocus }: {
  data: Network; signal?: NetworkSignal; onSelect: (signal?: NetworkSignal) => void; onFocus: (id: string) => void;
}) {
  const [kind, setKind] = useState("");
  const items = kind ? data.signals.filter((item) => item.type === kind) : data.signals;
  return <div className="network-patterns">
    <div className="network-field"><label htmlFor="network-pattern">Pattern type</label>
      <select id="network-pattern" value={kind} onChange={(event) => { setKind(event.target.value); onSelect(undefined); }}>
        <option value="">All patterns</option>
        {Object.entries(data.signal_counts).map(([name, count]) =>
          <option key={name} value={name}>{name} ({count}{name === "circular transfers" && data.cycles_truncated ? "+" : ""})</option>)}
      </select></div>
    {items.length ? <ul className="network-pattern-list" aria-label="Fraud signals">{items.map((item, index) =>
      <li key={`${item.type}/${item.anchor}/${index}`}>
        <button type="button" aria-pressed={signal === item} onClick={() => onSelect(signal === item ? undefined : item)}>
          <strong className="capitalize">{item.type}</strong><span>{item.entity?.label ?? item.anchor_label} · {item.account_count} accounts</span>
        </button>
      </li>)}</ul> : <p>No patterns match this view.</p>}
    {signal && <div className="network-pattern-detail" aria-label="Selected pattern">
      <strong className="capitalize">{signal.type}</strong>
      {signal.elapsed_seconds !== undefined && <p>{signal.elapsed_seconds.toLocaleString("en-IN")} seconds between transfers</p>}
      {signal.patterns && <p>Community {signal.community} · {signal.patterns.join(", ")}</p>}
      {signal.transaction_ids?.map((id) => <code title={id} key={id}>Transfer {id.slice(0, 8)}</code>)}
      <Button variant="outline" onClick={() => onFocus(signal.anchor)}>Explore {signal.anchor_label} <ArrowRight size={14} /></Button>
    </div>}
  </div>;
}
