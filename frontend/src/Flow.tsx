import { useEffect, useState } from "react";
import { STAGE_LABELS, STAGES, animationFrames, stageStates } from "./flow-logic";
import type { StageId, StageState } from "./flow-logic";
import type { Run } from "./types";

// Node geometry on a 1000 x 400 canvas. Columns read left to right in the order the request travels.
const NODES: Record<StageId, { x: number; y: number; w: number; h: number }> = {
  ingress: { x: 20, y: 160, w: 130, h: 64 },
  supervisor: { x: 190, y: 160, w: 150, h: 64 },
  retrieval: { x: 380, y: 14, w: 170, h: 56 },
  planning: { x: 380, y: 104, w: 170, h: 56 },
  writing: { x: 380, y: 194, w: 170, h: 56 },
  reviewer: { x: 380, y: 284, w: 170, h: 56 },
  policy: { x: 600, y: 104, w: 150, h: 64 },
  approval: { x: 600, y: 240, w: 150, h: 64 },
  execute: { x: 800, y: 104, w: 170, h: 64 },
  audit: { x: 800, y: 240, w: 170, h: 64 },
};

const EDGES: [StageId, StageId][] = [
  ["ingress", "supervisor"],
  ["supervisor", "retrieval"], ["supervisor", "planning"], ["supervisor", "writing"], ["supervisor", "reviewer"],
  ["reviewer", "policy"], ["policy", "approval"], ["approval", "execute"], ["execute", "audit"],
];

const REVEAL_MS = 480;

function center(stage: StageId) {
  const node = NODES[stage];
  return { x: node.x + node.w / 2, y: node.y + node.h / 2 };
}

export function usePlayback(run: Run | null): Record<StageId, StageState> {
  const states = stageStates(run);
  const frames = animationFrames(run);
  const runId = run?.id ?? "none";
  const [revealed, setRevealed] = useState(0);

  useEffect(() => {
    const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce || frames.length === 0) {
      setRevealed(frames.length);
      return;
    }
    setRevealed(0);
    let step = 0;
    const timer = setInterval(() => {
      step += 1;
      setRevealed(step);
      if (step >= frames.length) clearInterval(timer);
    }, REVEAL_MS);
    return () => clearInterval(timer);
    // The playback restarts only when a different run is shown or the number of revealed stages changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, frames.length]);

  const playing = revealed < frames.length;
  return Object.fromEntries(STAGES.map((stage) => {
    const index = frames.indexOf(stage);
    if (index < 0 || index >= revealed) return [stage, "idle"];
    if (playing && index === revealed - 1) return [stage, "active"];
    return [stage, states[stage]];
  })) as Record<StageId, StageState>;
}

export default function Flow({ run, shown }: { run: Run | null; shown: Record<StageId, StageState> }) {
  return <figure className="flow-figure" aria-label="Secure multi-agent flow diagram">
    <svg viewBox="0 0 1000 340" role="img" aria-labelledby="flow-title flow-desc" className="flow-svg">
      <title id="flow-title">Supervised flow with policy, approval and audit</title>
      <desc id="flow-desc">Ingress feeds the supervisor, which routes to four specialists. Their proposals pass the policy gate, approval gate, gateway execution and the audit trail.</desc>
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" className="arrow-head" />
        </marker>
      </defs>
      {EDGES.map(([from, to]) => {
        const a = center(from);
        const b = center(to);
        const lit = shown[to] !== "idle";
        return <line key={`${from}-${to}`} x1={a.x} y1={a.y} x2={b.x} y2={b.y}
          className={`flow-edge ${lit ? "lit" : ""}`} markerEnd="url(#arrow)" />;
      })}
      {STAGES.map((stage) => {
        const node = NODES[stage];
        const state = shown[stage];
        return <g key={stage} className={`flow-node state-${state}`} data-stage={stage} data-state={state}
          transform={`translate(${node.x} ${node.y})`}>
          <rect width={node.w} height={node.h} rx={12} />
          <text x={node.w / 2} y={node.h / 2 - 3} textAnchor="middle" className="node-label">{STAGE_LABELS[stage]}</text>
          <text x={node.w / 2} y={node.h / 2 + 14} textAnchor="middle" className="node-state">{state}</text>
        </g>;
      })}
    </svg>
    <figcaption>
      {run ? <>Showing run <code>{run.id.slice(0, 8)}</code>. Status <strong>{run.status.replaceAll("_", " ")}</strong>.</>
        : "Submit a task to watch the flow. Nodes light up as each stage completes."}
    </figcaption>
  </figure>;
}
