import { useStore } from "../store";
import type { PairErrorKind } from "../types";

const KIND_TEXT: Record<PairErrorKind, string> = {
  missing_clean: "缺无边界图",
  missing_boundary: "缺有边界图",
  duplicate: "同名重复",
  size_mismatch: "尺寸不同",
  undecodable: "无法解码",
  not_in_manifest: "不在清单（归档）",
};

export function PairErrors() {
  const pairErrors = useStore((s) => s.pairErrors);
  if (pairErrors.length === 0) return null;
  return (
    <section className="panel pair-errors">
      <h4>配对异常（{pairErrors.length}）</h4>
      <ul>
        {pairErrors.map((e, i) => (
          <li key={i} className={e.kind === "not_in_manifest" ? "warn" : "err"}>
            <b>[{KIND_TEXT[e.kind] ?? e.kind}]</b> {e.sample_id ?? "（未命名）"}：{e.detail}
          </li>
        ))}
      </ul>
    </section>
  );
}
