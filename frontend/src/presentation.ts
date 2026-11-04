import type { ReviewItems, WorkObject, WorkRelation } from "./types";

export const ROLE_LABELS = {
  undecided: "用途待定",
  comparison_candidate: "拟作比较候选",
  context: "背景／关系参与者",
  excluded: "不纳入比较",
} as const;
// Use full arrays, including deleted rows. Sorting/filtering must never renumber items.
export function objectNumber(o: WorkObject, doc: ReviewItems | null): string {
  return String((doc?.objects.findIndex(x => x.instance_id === o.instance_id) ?? -1) + 1).padStart(2, "0");
}
export function relationNumber(r: WorkRelation, doc: ReviewItems | null): string {
  return String((doc?.relations.findIndex(x => x.relation_instance_id === r.relation_instance_id) ?? -1) + 1).padStart(2, "0");
}
export function shortName(o: WorkObject): string {
  return o.short_name?.trim() || o.observed_name || "未命名对象";
}
