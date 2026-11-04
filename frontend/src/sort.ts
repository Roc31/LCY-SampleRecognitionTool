import type { WorkObject } from "./types";

/** instance_id 自然序比较：数字段按数值比较（M2 < M10），其余按字符串。 */
export function compareInstanceIds(a: string, b: string): number {
  const pa = a.split(/(\d+)/);
  const pb = b.split(/(\d+)/);
  const n = Math.max(pa.length, pb.length);
  for (let i = 0; i < n; i++) {
    const x = pa[i] ?? "";
    const y = pb[i] ?? "";
    if (x === y) continue;
    const nx = /^\d+$/.test(x) ? Number(x) : NaN;
    const ny = /^\d+$/.test(y) ? Number(y) : NaN;
    if (!Number.isNaN(nx) && !Number.isNaN(ny)) return nx - ny;
    return x < y ? -1 : 1;
  }
  return 0;
}

/**
 * 复核排序（2.3）：已归类对象按 o_id 字符串升序聚集，同 o_id 内按 instance_id
 * 自然序；未归类的现代对象保持原顺序排在后面。返回新数组，不改原数组。
 */
export function sortObjectsForReview(objects: WorkObject[]): WorkObject[] {
  const classified = objects.filter((o) => o.o_id !== null);
  const unclassified = objects.filter((o) => o.o_id === null);
  classified.sort((a, b) => {
    const oa = a.o_id ?? "";
    const ob = b.o_id ?? "";
    if (oa !== ob) return oa < ob ? -1 : 1;
    return compareInstanceIds(a.instance_id, b.instance_id);
  });
  return [...classified, ...unclassified];
}
