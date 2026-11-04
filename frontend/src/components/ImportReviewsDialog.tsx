import { useRef, useState } from "react";
import { api } from "../api";
import { useStore } from "../store";
import type { ImportReviewResult } from "../types";
import { ITEM_STATUS_TEXT } from "./CardsPanel";

interface ParsedEnvelope {
  sampleId: string;
  fileName: string;
  raw: object;
}

/** 导入复核结果：从团队成员处收回的复核 JSON（工具「导出已复核 JSON」的单样本文件）。 */
export function ImportReviewsDialog({ onClose, embedded=false, onImported }: { onClose?: () => void; embedded?:boolean; onImported?:()=>void }) {
  const toast = useStore((s) => s.toast);
  const fileRef = useRef<HTMLInputElement>(null);
  const [envelopes, setEnvelopes] = useState<ParsedEnvelope[]>([]);
  const [result, setResult] = useState<ImportReviewResult | null>(null);
  const [importing, setImporting] = useState(false);
  const duplicateIds = [...new Set(envelopes.map(e => e.sampleId))].filter(id => envelopes.filter(e => e.sampleId === id).length > 1);

  const readFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const parsed: ParsedEnvelope[] = [];
    for (const f of Array.from(files)) {
      try {
        const text = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result));
          reader.onerror = () => reject(new Error("读取失败"));
          reader.readAsText(f, "utf-8");
        });
        const obj = JSON.parse(text) as { metadata?: { sample_id?: string } };
        const sid = obj?.metadata?.sample_id;
        if (!sid) {
          toast(`文件 ${f.name} 缺少 metadata.sample_id，已忽略`, "error");
          continue;
        }
        parsed.push({ sampleId: sid, fileName: f.name, raw: obj });
      } catch {
        toast(`文件 ${f.name} 不是合法 JSON，已忽略`, "error");
      }
    }
    // Never silently choose the last teammate's file for a duplicated sample.
    setEnvelopes(parsed);
    setResult(null);
    if(embedded && parsed.length && new Set(parsed.map(e=>e.sampleId)).size===parsed.length) await doImport(false,parsed);
  };

  const doImport = async (force: boolean, chosen:ParsedEnvelope[]=envelopes) => {
    if(new Set(chosen.map(e=>e.sampleId)).size!==chosen.length)return;
    const payload = force
      ? chosen.filter((e) => result?.conflicts.some((c) => c.sample_id === e.sampleId))
      : chosen;
    if (payload.length === 0) {
      toast("没有可导入的复核文件", "error");
      return;
    }
    setImporting(true);
    try {
      if (useStore.getState().dirty && !(await useStore.getState().saveReview(true, true))) return;
      const r = await api.importReviews(payload.map((e) => e.raw), force);
      if (force && result) {
        // 强制覆盖：把冲突解决结果合并进上一次结果
        setResult({
          imported: [...result.imported, ...r.imported],
          skipped: [...result.skipped,...r.skipped],
          conflicts: r.conflicts,
        });
        toast(`强制导入完成：覆盖 ${r.imported.length} 份`, "success");
      } else {
        setResult(r);
        toast(
          `导入完成：已导入 ${r.imported.length} 份，跳过 ${r.skipped.length} 份，冲突 ${r.conflicts.length} 份`,
          r.conflicts.length > 0 ? "info" : "success"
        );
      }
      await useStore.getState().scanQuiet();
      onImported?.();
      const state = useStore.getState();
      if (state.currentSampleId && r.imported.some(x => x.sample_id === state.currentSampleId) && !state.dirty && !state.saving) {
        useStore.setState({detail:null});
        await useStore.getState().openSample(state.currentSampleId);
      }
    } catch (e) {
      toast(`导入失败：${(e as Error).message}`, "error");
    } finally {
      setImporting(false);
    }
  };

  const content = (
      <section className={embedded?"team-card import-inline":"modal import-modal"} onClick={(e) => e.stopPropagation()}>
        <div className="dialog-heading">
          <div>
            <h3>导入复核结果</h3>
            {!embedded&&<p className="hint">
              多选成员交回的 json 文件夹中的样本文件，支持 working 草稿和 reviewed 正式结果。
              本地已有不同内容时先报告冲突；相同内容跳过。
            </p>}
          </div>
          {!embedded&&<button onClick={onClose}>关闭</button>}
        </div>

        <div className="form-row">
          <input
            ref={fileRef}
            type="file"
            multiple
            accept=".json"
            hidden={embedded}
            onChange={(e) => void readFiles(e.target.files)}
          />
          {embedded&&<button className="primary choose-team-json" disabled={importing} onClick={()=>fileRef.current?.click()}>{importing?'导入中…':'导入json'}</button>}
          {(!embedded||duplicateIds.length>0)&&<button
            className="primary"
            disabled={importing || envelopes.length === 0 || duplicateIds.length > 0}
            onClick={() => void doImport(false)}
          >
            {importing ? "导入中…" : `导入（${envelopes.length} 份）`}
          </button>}
        </div>
        {duplicateIds.length > 0 && <div className="duplicate-import" role="alert"><strong>同一样本有多份文件，请选择一份。</strong>{duplicateIds.map(id => <div key={id}><h4>{id}</h4>{envelopes.map((e,index) => e.sampleId !== id ? null : <div className="duplicate-choice" key={index}><span>{e.fileName} · {String((e.raw as {metadata?:{reviewer?:string}}).metadata?.reviewer || '未署名')}</span><button onClick={() => {const chosen=envelopes.filter((x,i) => x.sampleId !== id || i === index);setEnvelopes(chosen);if(embedded&&new Set(chosen.map(e=>e.sampleId)).size===chosen.length)void doImport(false,chosen)}}>使用这份</button></div>)}</div>)}</div>}

        {envelopes.length > 0 && (
          <div className="import-section">
            <h6>识别到的样本（{envelopes.length}）</h6>
            <div className="import-id-list">
              {envelopes.map((e,i) => (
                <span key={`${e.sampleId}-${i}`} className="chip" title={e.fileName}>
                  {e.sampleId}
                </span>
              ))}
            </div>
          </div>
        )}

        {result && (
          <div className="import-result">
            <div className="import-col ok">
              <h6>已导入（{result.imported.length}）</h6>
              <ul>
                {result.imported.map((x) => (
                  <li key={x.sample_id}>
                    <b>{x.sample_id}</b> · {x.reviewer || "（未署名）"} ·{" "}
                    {ITEM_STATUS_TEXT[x.sample_review_status] ?? x.sample_review_status} · 修订{" "}
                    {x.revision}
                  </li>
                ))}
              </ul>
            </div>
            <div className="import-col">
              <h6>已跳过（{result.skipped.length}）</h6>
              <ul>
                {result.skipped.map((x) => (
                  <li key={x.sample_id}>
                    <b>{x.sample_id}</b> · {x.reason}
                  </li>
                ))}
              </ul>
            </div>
            <div className="import-col warn">
              <h6>冲突（{result.conflicts.length}）</h6>
              <ul>
                {result.conflicts.map((x) => (
                  <li key={x.sample_id}>
                    <b>{x.sample_id}</b> · {x.reason}
                    <br />
                    本地：{x.local_reviewer || "（未署名）"} {x.local_updated_at}
                    <br />
                    导入：{x.imported_reviewer || "（未署名）"} {x.imported_updated_at}
                  </li>
                ))}
              </ul>
              {result.conflicts.length > 0 && (
                <button
                  className="danger-btn"
                  disabled={importing}
                  onClick={() => void doImport(true)}
                >
                  强制覆盖导入（仅 {result.conflicts.length} 份冲突样本）
                </button>
              )}
            </div>
          </div>
        )}
      </section>
  );
  return embedded?content:<div className="modal-mask" onClick={onClose}>{content}</div>;
}
