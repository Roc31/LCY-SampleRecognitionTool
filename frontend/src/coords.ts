import type { Region } from "./types";

/**
 * 坐标换算统一约定：
 * 归一化坐标 0–999，999 为右/下边界。
 * 显示像素 = v / 999 * W（或 H）。全应用只允许这一套换算。
 */
export const NORM_MAX = 999;

export function normToPx(v: number, size: number): number {
  return (v / NORM_MAX) * size;
}

export function pxToNorm(px: number, size: number): number {
  return Math.round((px / size) * NORM_MAX);
}

export function clampRegion(r: Region): Region {
  const clamp = (v: number) => Math.max(0, Math.min(NORM_MAX, Math.round(v)));
  let [x1, y1, x2, y2] = r.map(clamp) as Region;
  if (x2 < x1) [x1, x2] = [x2, x1];
  if (y2 < y1) [y1, y2] = [y2, y1];
  if (x2 === x1) x2 = Math.min(NORM_MAX, x1 + 1);
  if (y2 === y1) y2 = Math.min(NORM_MAX, y1 + 1);
  return [x1, y1, x2, y2];
}

export function regionCenter(r: Region, w: number, h: number): [number, number] {
  return [normToPx((r[0] + r[2]) / 2, w), normToPx((r[1] + r[3]) / 2, h)];
}

export function regionsContainPoint(r: Region, nx: number, ny: number): boolean {
  return nx >= r[0] && nx <= r[2] && ny >= r[1] && ny <= r[3];
}

export function unionRegions(regions: Region[]): Region | null {
  if (regions.length === 0) return null;
  let x1 = NORM_MAX, y1 = NORM_MAX, x2 = 0, y2 = 0;
  for (const r of regions) {
    x1 = Math.min(x1, r[0]);
    y1 = Math.min(y1, r[1]);
    x2 = Math.max(x2, r[2]);
    y2 = Math.max(y2, r[3]);
  }
  return [x1, y1, x2, y2];
}

/** o_id 稳定哈希配色：跨样本一致；未归类由调用方用灰色。 */
export function colorForOId(oId: string | null): string {
  if (!oId) return "#8a8a8a";
  let h = 0;
  for (let i = 0; i < oId.length; i++) {
    h = (h * 31 + oId.charCodeAt(i)) >>> 0;
  }
  const number = Number(oId.replace(/\D/g, ""));
  const hue = Number.isFinite(number) ? (number * 137.508) % 360 : h % 360;
  return `hsl(${hue}, 62%, 42%)`;
}

/** 总览关系线沿用对象色，保持在复杂照片上可辨。 */
export function relColorForOId(oId: string | null): string {
  return oId ? colorForOId(oId) : "#555555";
}

export function pointInRegionPx(
  px: number,
  py: number,
  r: Region,
  w: number,
  h: number
): boolean {
  const x1 = normToPx(r[0], w);
  const y1 = normToPx(r[1], h);
  const x2 = normToPx(r[2], w);
  const y2 = normToPx(r[3], h);
  return px >= x1 && px <= x2 && py >= y1 && py <= y2;
}
