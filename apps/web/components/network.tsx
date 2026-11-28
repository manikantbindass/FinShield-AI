"use client";

import { Background, Controls, MarkerType, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";

export type Network = {
  projection: string;
  sample_size: number;
  components: number;
  communities: number;
  truncated: boolean;
  nodes: { id: string; label: string; centrality: number; flagged: boolean; community: number | null }[];
  edges: { source: string; target: string; count: number }[];
  signals: { type: string; nodes: string[] }[];
};

export function NetworkDiagram({ data }: { data: Network }) {
  const columns = Math.min(6, Math.ceil(Math.sqrt(data.nodes.length)));
  const nodes: Node[] = data.nodes.map((node, index) => ({
    id: node.id,
    data: { label: node.label },
    position: { x: (index % columns) * 182, y: Math.floor(index / columns) * 92 },
    className: node.flagged ? "flagged-node" : "plain-node",
  }));
  const edges: Edge[] = data.edges.map(({ source, target, count }) => ({
    id: source + "-" + target, source, target,
    label: count > 1 ? String(count) : undefined, markerEnd: { type: MarkerType.ArrowClosed },
  }));
  return <div className="network-canvas" aria-label="Account transfer network">
    <ReactFlow nodes={nodes} edges={edges} fitView fitViewOptions={{ padding: 0.25 }}
      nodesDraggable={false} nodesConnectable={false} minZoom={0.15} maxZoom={1.4}>
      <Background gap={20} color="#c3cfdf" /><Controls showInteractive={false} />
    </ReactFlow>
  </div>;
}
