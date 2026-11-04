/**
 * 关系连线正交路由（2.2 功能C）。
 * 全部在 0–999 归一化坐标系内计算，渲染时再换算为像素。
 * - 锚点：对象框四边中点，取曼哈顿距离最短的一对边。
 * - 路由：只含水平/垂直线段，从源锚点沿法线伸出、沿目标法线进入，1–2 个拐点。
 * - 多参与者 / V 类：节点位置按粗网格采样，避开标注框与其他节点。
 */
import { NORM_MAX } from "./coords";
import type { Region } from "./types";

export type EdgeSide = "n" | "e" | "s" | "w";

export interface Anchor {
  x: number;
  y: number;
  side: EdgeSide;
}

export interface RoutePoint {
  x: number;
  y: number;
}

const SIDES: EdgeSide[] = ["n", "e", "s", "w"];

/** 各边的外法线方向 */
const NORMAL: Record<EdgeSide, [number, number]> = {
  n: [0, -1],
  e: [1, 0],
  s: [0, 1],
  w: [-1, 0],
};

/** 沿法线伸出的 stub 长度（归一化坐标） */
const STUB = 24;

export function edgeAnchors(u: Region): Record<EdgeSide, RoutePoint> {
  const [x1, y1, x2, y2] = u;
  const cx = (x1 + x2) / 2;
  const cy = (y1 + y2) / 2;
  return {
    n: { x: cx, y: y1 },
    e: { x: x2, y: cy },
    s: { x: cx, y: y2 },
    w: { x: x1, y: cy },
  };
}

function manhattan(a: RoutePoint, b: RoutePoint): number {
  return Math.abs(a.x - b.x) + Math.abs(a.y - b.y);
}

/** 两个框之间曼哈顿距离最短的一对边缘锚点 */
export function bestAnchorPair(a: Region, b: Region): { src: Anchor; dst: Anchor } {
  const ea = edgeAnchors(a);
  const eb = edgeAnchors(b);
  let best: { src: Anchor; dst: Anchor } | null = null;
  let bestD = Infinity;
  for (const sa of SIDES) {
    for (const sb of SIDES) {
      const d = manhattan(ea[sa], eb[sb]);
      if (d < bestD) {
        bestD = d;
        best = {
          src: { ...ea[sa], side: sa },
          dst: { ...eb[sb], side: sb },
        };
      }
    }
  }
  return best!;
}

/** 框上离指定点最近的边缘锚点 */
export function nearestAnchor(u: Region, p: RoutePoint): Anchor {
  const ea = edgeAnchors(u);
  let best: Anchor = { ...ea.n, side: "n" };
  let bestD = Infinity;
  for (const s of SIDES) {
    const d = manhattan(ea[s], p);
    if (d < bestD) {
      bestD = d;
      best = { ...ea[s], side: s };
    }
  }
  return best;
}

/** 依据来向推断进入节点时应使用的“边”（法线朝向来线方向） */
export function sideToward(from: RoutePoint, to: RoutePoint): EdgeSide {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  if (Math.abs(dx) >= Math.abs(dy)) return dx >= 0 ? "w" : "e";
  return dy >= 0 ? "n" : "s";
}

function dedupe(pts: RoutePoint[]): RoutePoint[] {
  const out: RoutePoint[] = [];
  for (const p of pts) {
    const last = out[out.length - 1];
    if (last && Math.abs(last.x - p.x) < 0.5 && Math.abs(last.y - p.y) < 0.5) continue;
    // 共线中间点剔除
    if (out.length >= 2) {
      const a = out[out.length - 2];
      const b = out[out.length - 1];
      if (
        (Math.abs(a.x - b.x) < 0.5 && Math.abs(b.x - p.x) < 0.5) ||
        (Math.abs(a.y - b.y) < 0.5 && Math.abs(b.y - p.y) < 0.5)
      ) {
        out[out.length - 1] = p;
        continue;
      }
    }
    out.push(p);
  }
  return out;
}

/** 源锚点 → 目标锚点的正交路由（含法线 stub，1–2 个拐点） */
export function routeAnchors(src: Anchor, dst: Anchor): RoutePoint[] {
  const s1: RoutePoint = {
    x: src.x + NORMAL[src.side][0] * STUB,
    y: src.y + NORMAL[src.side][1] * STUB,
  };
  const t1: RoutePoint = {
    x: dst.x + NORMAL[dst.side][0] * STUB,
    y: dst.y + NORMAL[dst.side][1] * STUB,
  };
  const pts: RoutePoint[] = [{ x: src.x, y: src.y }, s1];
  if (Math.abs(s1.x - t1.x) >= 0.5 && Math.abs(s1.y - t1.y) >= 0.5) {
    // 源法线为水平方向时先水平走，反之先垂直走，保证拐点少且顺法线
    const horizontalFirst = src.side === "e" || src.side === "w";
    pts.push(horizontalFirst ? { x: t1.x, y: s1.y } : { x: s1.x, y: t1.y });
  }
  pts.push(t1, { x: dst.x, y: dst.y });
  return dedupe(pts);
}

/** 按 [首点, ...中间点, 尾点] 逐段正交连接（水平优先补拐点） */
export function routeVia(points: RoutePoint[]): RoutePoint[] {
  if (points.length === 0) return [];
  const out: RoutePoint[] = [points[0]];
  for (let i = 1; i < points.length; i++) {
    const p = out[out.length - 1];
    const q = points[i];
    if (Math.abs(p.x - q.x) < 0.5 || Math.abs(p.y - q.y) < 0.5) {
      out.push(q);
    } else {
      out.push({ x: q.x, y: p.y });
      out.push(q);
    }
  }
  return dedupe(out);
}

/**
 * 关系节点智能避让：粗网格采样候选点，不落入任何标注框（含 margin）、
 * 不与其他节点过近，离参与者质心曼哈顿距离近者优先。
 */
export function placeNode(
  participantUnions: Region[],
  obstacles: Region[],
  taken: RoutePoint[]
): RoutePoint {
  const cx =
    participantUnions.reduce((a, u) => a + (u[0] + u[2]) / 2, 0) / participantUnions.length;
  const cy =
    participantUnions.reduce((a, u) => a + (u[1] + u[3]) / 2, 0) / participantUnions.length;
  const edge = 24; // 距图像边缘最小距离
  const margin = 16; // 距标注框 margin
  const step = 55;
  let best: RoutePoint | null = null;
  let bestD = Infinity;
  for (let gx = edge; gx <= NORM_MAX - edge; gx += step) {
    for (let gy = edge; gy <= NORM_MAX - edge; gy += step) {
      const p = { x: gx, y: gy };
      if (taken.some((t) => Math.abs(t.x - gx) < 30 && Math.abs(t.y - gy) < 30)) continue;
      const hit = obstacles.some(
        (u) => gx > u[0] - margin && gx < u[2] + margin && gy > u[1] - margin && gy < u[3] + margin
      );
      if (hit) continue;
      const d = manhattan(p, { x: cx, y: cy });
      if (d < bestD) {
        bestD = d;
        best = p;
      }
    }
  }
  if (best) return best;
  // 兜底：质心就近找一个不撞框的位置，或直接钳位质心
  const clamp = (v: number) => Math.max(edge, Math.min(NORM_MAX - edge, v));
  return { x: clamp(cx), y: clamp(cy) };
}
