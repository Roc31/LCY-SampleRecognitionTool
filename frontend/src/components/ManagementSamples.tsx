import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../api";
import { useStore } from "../store";
import type { ExportImagesResult, RunState } from "../types";
import {ReviewNotesExport} from "./ReviewNotesExport";
import { ExportAccess } from "./ExportAccess";

export const RUN_STATE_TEXT: Record<RunState, string> = {
  none: "尚未识别",
  queued: "队列中",
  running: "运行中",
  failed: "识别失败",
  attention: "需纠正",
  done: "待复核",
  reviewed: "已复核",
};

export function ManagementSamples() {
  const samples = useStore((s) => s.samples);
  const filters = useStore((s) => s.filters);
  const setFilters = useStore((s) => s.setFilters);
  const selectedIds = useStore((s) => s.selectedIds);
  const toggleSelect = useStore((s) => s.toggleSelect);
  const selectFiltered = useStore((s) => s.selectFiltered);
  const selectAll = useStore((s) => s.selectAll);
  const clearSelection = useStore((s) => s.clearSelection);
  const filteredSamples = useStore((s) => s.filteredSamples);
  const openSample = useStore((s) => s.openSample);
  const currentSampleId = useStore((s) => s.currentSampleId);
  const selectedRelationId = useStore((s) => s.selectedRelationId);
  const startRun = useStore((s) => s.startRun);
  const runId = useStore((s) => s.runId);
  const runInfo = useStore((s) => s.runInfo);
  const runAction = useStore((s) => s.runAction);
  const toast = useStore((s) => s.toast);
  const [lastDataExport, setLastDataExport] = useState<Awaited<ReturnType<typeof api.exportResults>> | null>(null);
  const [imageOutputDir, setImageOutputDir] = useState(() => localStorage.getItem("huizhou.imageOutputDir") || "");

  const [exportOpen, setExportOpen] = useState(false);
  const [exportToken, setExportToken] = useState('');
  const [imageExportOpen, setImageExportOpen] = useState(false);
  const [exportScope, setExportScope] = useState<"current" | "selected">("selected");
  const [imageScope, setImageScope] = useState<"current" | "selected">("current");
  const [exportVersion, setExportVersion] = useState<"raw" | "reviewed" | "working">("reviewed");
  const [exportFormats, setExportFormats] = useState<Set<string>>(new Set(["json"]));
  const [exporting, setExporting] = useState(false);
  // 2.3：导出图片
  const [imgBase, setImgBase] = useState<"clean" | "boundary">("clean");
  const [imgVersion, setImgVersion] = useState<"reviewed" | "raw">("reviewed");
  const [imgLayers, setImgLayers] = useState({
    boxes: true,
    labels: true,
    envelopes: false,
    boundary_lines: false,
    relations: false,
  });
  const [exportingImg, setExportingImg] = useState(false);
  const [imgRelationScope, setImgRelationScope] = useState<"focus" | "all">("focus");
  const [lastImageExport, setLastImageExport] = useState<ExportImagesResult | null>(null);

  useEffect(() => {
    if(!exportToken){setExportOpen(false);setImageExportOpen(false);setLastDataExport(null);setLastImageExport(null);return;}
    let active=true;
    void api.latestImageExport(exportToken).then(result=>{if(active)setLastImageExport(result)}).catch(e=>{if(active&&e instanceof ApiError&&e.status===401)setExportToken('')});
    return()=>{active=false};
  }, [exportToken]);

  const ordered = useMemo(() => samples.filter(p => p.in_manifest)
    .sort((a, b) => a.sample_id.localeCompare(b.sample_id, 'en', { numeric: true })), [samples]);
  const serials = useMemo(() => new Map(ordered.map((p, i) => [p.sample_id, String(i + 1).padStart(3, "0")])), [ordered]);
  const filtered = filteredSamples().filter(p => p.in_manifest);
  const dataIds = exportScope === "current" ? (currentSampleId ? [currentSampleId] : []) : [...selectedIds];
  const imageIds = imageScope === "current" ? (currentSampleId ? [currentSampleId] : []) : [...selectedIds];
  const filteredSelectable = useMemo(
    () => filtered.filter((p) => p.in_manifest).length,
    [filtered]
  );
  const allSelectable = ordered.length;
  const scenes = useMemo(() => [...new Set(samples.map((p) => p.scene_id))].sort(), [samples]);
  const buildings = useMemo(
    () => [...new Set(samples.map((p) => p.building_name))].sort(),
    [samples]
  );

  const doExport = async () => {
    const ids = dataIds;
    if (ids.length === 0) {
      toast("请先勾选要导出的样本", "error");
      return;
    }
    if (exportFormats.size === 0) {
      toast("请至少选择一种导出格式", "error");
      return;
    }
    setExporting(true);
    setLastDataExport(null);
    try {
      if (useStore.getState().dirty && !(await useStore.getState().saveReview(true, true))) return;
      const r = await api.exportResults(ids, exportVersion, [...exportFormats], undefined, false, exportToken);
      setLastDataExport(r);
      toast(
        `导出完成：${r.files.length} 个文件，目录 ${r.dir}` +
          (r.skipped.length > 0 ? `；跳过 ${r.skipped.length} 个` : ""),
        "success"
      );
    } catch (e) {
      if(e instanceof ApiError&&e.status===401)setExportToken('');
      toast(`导出失败：${(e as Error).message}`, "error");
    } finally {
      setExporting(false);
    }
  };

  const doExportImages = async () => {
    const ids = imageIds;
    if (ids.length === 0) {
      toast("请先勾选要导出的样本", "error");
      return;
    }
    setExportingImg(true);
    try {
      const r = await api.exportImages({
        sample_ids: ids,
        base: imgBase,
        version: imgVersion,
        ...(imageOutputDir ? { output_dir: imageOutputDir } : {}),
        ...imgLayers,
        ...(imgLayers.relations && imageScope === "current" && imgVersion === "reviewed" && imgRelationScope === "focus" && selectedRelationId
          ? { relation_id: selectedRelationId } : {}),
      }, exportToken);
      setLastImageExport(r);
      toast(
        `图片导出完成：${r.files.length} 张；目录和打开按钮已显示在弹窗中` +
          (r.skipped.length > 0 ? `；跳过 ${r.skipped.length} 个` : ""),
        "success"
      );
    } catch (e) {
      if(e instanceof ApiError&&e.status===401)setExportToken('');
      toast(`图片导出失败：${(e as Error).message}`, "error");
    } finally {
      setExportingImg(false);
    }
  };

  const openImageExport = async () => {
    if (!lastImageExport) return;
    try {
      await api.openImageExport(lastImageExport.export_id, exportToken);
    } catch (e) {
      if(e instanceof ApiError&&e.status===401)setExportToken('');
      toast(`无法自动打开文件夹：${(e as Error).message}。目录：${lastImageExport.dir}`, "error");
    }
  };

  const pickImageOutput = async () => {
    try {
      const result = await api.pickDirectory();
      if (result.path) {
        setImageOutputDir(result.path);
        localStorage.setItem("huizhou.imageOutputDir", result.path);
      }
    } catch (e) { toast(`选择目录失败：${(e as Error).message}`, "error"); }
  };

  const toggleImgLayer = (key: keyof typeof imgLayers) => {
    setImgLayers((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const toggleFormat = (f: string) => {
    setExportFormats((prev) => {
      const next = new Set(prev);
      if (next.has(f)) next.delete(f);
      else next.add(f);
      return next;
    });
  };

  return (
    <section className="panel sample-list">
      <h4>全部样本（{filtered.length} / {ordered.length}）</h4>
      <div className="filter-row">
        <input
          placeholder="搜索样本 ID"
          value={filters.search}
          onChange={(e) => setFilters({ search: e.target.value })}
        />
      </div>
      <details className="sample-filters"><summary>筛选场景与状态</summary><div className="filter-row">
        <select value={filters.scene} onChange={(e) => setFilters({ scene: e.target.value })}>
          <option value="">全部场景</option>
          {scenes.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <select
          value={filters.building}
          onChange={(e) => setFilters({ building: e.target.value })}
        >
          <option value="">全部建筑</option>
          {buildings.map((b) => (
            <option key={b} value={b}>
              {b}
            </option>
          ))}
        </select>
      </div>
      <div className="filter-row">
        <select
          value={filters.runState}
          onChange={(e) => setFilters({ runState: e.target.value as RunState | "" })}
        >
          <option value="">全部状态</option>
          {(Object.keys(RUN_STATE_TEXT) as RunState[]).map((k) => (
            <option key={k} value={k}>
              {RUN_STATE_TEXT[k]}
            </option>
          ))}
        </select>
        <label className="inline-check">
          <input
            type="checkbox"
            checked={filters.needReview}
            onChange={(e) => setFilters({ needReview: e.target.checked })}
          />
          仅看待复核
        </label>
      </div>
      </details><div className="btn-row">
        <button onClick={selectFiltered}>选中当前 {filteredSelectable} 项</button>
        <button onClick={selectAll} title={`${"全库"} ${allSelectable} 个`}>{"全库"}</button>
        <button onClick={clearSelection}>清除选择</button>
      </div>

      <ul className="sample-items">
        {filtered.map((p) => (
          <li
            key={p.sample_id}
            className={[
              p.sample_id === currentSampleId ? "active" : "",
              p.in_manifest ? "" : "archived",
            ].join(" ")}
          >
            <input
              type="checkbox"
              checked={selectedIds.has(p.sample_id)}
              onChange={(e) => toggleSelect(p.sample_id, e.target.checked)}
            />
            <span className="sample-serial">{serials.get(p.sample_id) ?? "—"}</span>
            <button className="link" onClick={() => void openSample(p.sample_id)}>
              {p.sample_id}
            </button>
            <span className="building" title={p.building_name}>
              {p.building_name}
            </span>
            <span className={`state-badge st-${p.run_state}`}>{RUN_STATE_TEXT[p.run_state]}</span>
            {!p.in_manifest && <span className="state-badge st-arch">归档</span>}
          </li>
        ))}
      </ul>

      <div className="btn-column">
        <button className="primary" onClick={() => void startRun()}>
          开始识别选中样本
        </button>
        <button disabled={!runId || !runInfo || !["queued", "running", "paused"].includes(runInfo.status)} onClick={() => void runAction("cancel")}>
          取消剩余队列
        </button>
        <ExportAccess token={exportToken} onTokenChange={setExportToken}><div className="export-actions">
          <button onClick={() => {setExportScope('selected');setLastDataExport(null);setExportOpen(true)}}>导出数据</button>
          <button onClick={() => setImageExportOpen(true)}>导出标注图片</button>
          <ReviewNotesExport accessToken={exportToken}/>
        </div></ExportAccess>
      </div>

      {exportToken && exportOpen && (
        <div className="modal-mask" onClick={() => setExportOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="dialog-heading"><div><h3>导出数据</h3><p className="hint">生成 JSON、CSV 或 XLSX 记录。</p></div><button onClick={() => setExportOpen(false)}>关闭</button></div>
            <div className="export-scope" role="group" aria-label="数据导出范围">
              <label><input type="radio" name="data-scope" checked={exportScope === "current"} onChange={() => setExportScope("current")} />当前样本 {currentSampleId ?? "（未打开）"}</label>
              <label><input type="radio" name="data-scope" checked={exportScope === "selected"} onChange={() => setExportScope("selected")} />已勾选的 {selectedIds.size} 个样本</label>
            </div>
            <p className="export-count">本次导出 {dataIds.length} 个样本；没有对应版本的样本会列入跳过清单。</p>
            <div className="form-row">
              <label>版本</label>
              <select
                value={exportVersion}
                onChange={(e) => setExportVersion(e.target.value as "raw" | "reviewed" | "working")}
              >
                <option value="raw">raw（模型原始结果）</option>
                <option value="reviewed">reviewed（已复核正式版，不含草稿）</option>
                <option value="working">working（团队交接，含草稿与待核项）</option>
              </select>
            </div>
            <div className="form-row">
              <label>格式</label>
              {["json", "csv", "xlsx"].map((f) => (
                <label key={f} className="inline-check">
                  <input
                    type="checkbox"
                    checked={exportFormats.has(f)}
                    onChange={() => toggleFormat(f)}
                  />
                  {f}
                </label>
              ))}
            </div>
            <div className="modal-actions">
              <button className="primary" disabled={exporting || dataIds.length === 0} onClick={() => void doExport()}>
                {exporting ? "导出中…" : "确认导出"}
              </button>
            </div>
            {lastDataExport && <div className="data-export-result" role="status"><strong>已导出 {lastDataExport.files.filter(f => /[\\/]json[\\/]/.test(f)).length} 份样本 JSON</strong><code>{lastDataExport.dir}</code><button onClick={() => void navigator.clipboard.writeText(lastDataExport.dir).then(() => toast('已复制目录','success')).catch(() => toast('请选中路径手动复制'))}>复制目录</button><p>把该目录下 json 文件夹中的样本文件交回研究者。跳过 {lastDataExport.skipped.length} 项。</p>{lastDataExport.skipped.length > 0 && <details><summary>查看跳过清单</summary>{lastDataExport.skipped.map((x,i) => <p key={i}>{String((x as {sample_id?:string}).sample_id)} · {String((x as {reason?:string}).reason)}</p>)}</details>}</div>}
          </div>
        </div>
      )}


      {exportToken && imageExportOpen && (
        <div className="modal-mask" onClick={() => setImageExportOpen(false)}>
          <div className="modal image-export-modal" onClick={(e) => e.stopPropagation()}>
            <div className="dialog-heading"><div><h3>导出标注图片</h3><p className="hint">按底图和图层生成独立 PNG，不影响数据导出。</p></div><button onClick={() => setImageExportOpen(false)}>关闭</button></div>
            <div className="export-scope" role="group" aria-label="图片导出范围">
              <label><input type="radio" name="image-scope" checked={imageScope === "current"} onChange={() => setImageScope("current")} />当前样本 {currentSampleId ?? "（未打开）"}</label>
              <label><input type="radio" name="image-scope" checked={imageScope === "selected"} onChange={() => setImageScope("selected")} />已勾选的 {selectedIds.size} 个样本</label>
            </div>
            <p className="export-count">本次最多生成 {imageIds.length} 张图片；没有对应识别结果的样本会跳过。</p>
            <div className="image-output-choice"><label htmlFor="image-output-path">保存位置</label><input id="image-output-path" value={imageOutputDir}
                placeholder="默认：data/exports；也可手动粘贴目录"
                onChange={e => { setImageOutputDir(e.target.value); localStorage.setItem("huizhou.imageOutputDir", e.target.value); }} />
              <button type="button" onClick={() => void pickImageOutput()}>选择目录…</button>
              {imageOutputDir && <button type="button" onClick={() => { setImageOutputDir(""); localStorage.removeItem("huizhou.imageOutputDir"); }}>恢复默认</button>}
            </div>
            <div className="export-divider">
              <h4 className="export-section-title">图像来源</h4>
              <div className="form-row">
                <label>底图</label>
                <select
                  value={imgBase}
                  onChange={(e) => setImgBase(e.target.value as "clean" | "boundary")}
                >
                  <option value="clean">无边界图</option>
                  <option value="boundary">有边界图</option>
                </select>
              </div>
              <div className="form-row">
                <label>数据版本</label>
                <select
                  value={imgVersion}
                  onChange={(e) => setImgVersion(e.target.value as "reviewed" | "raw")}
                >
                  <option value="reviewed">复核版优先（含草稿，无复核版回退模型结果）</option>
                  <option value="raw">模型原始结果</option>
                </select>
              </div>
              <h4 className="export-section-title">叠加标注</h4>
              <div className="export-layer-grid">
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={imgLayers.boxes}
                    onChange={() => toggleImgLayer("boxes")}
                  />
                  对象框
                </label>
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={imgLayers.labels}
                    onChange={() => toggleImgLayer("labels")}
                  />
                  名称标签
                </label>
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={imgLayers.envelopes}
                    onChange={() => toggleImgLayer("envelopes")}
                  />
                  空间包络
                </label>
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={imgLayers.boundary_lines}
                    onChange={() => toggleImgLayer("boundary_lines")}
                  />
                  研究边界线
                </label>
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={imgLayers.relations}
                    onChange={() => toggleImgLayer("relations")}
                  />
                  关系线
                </label>
              </div>
              {imgLayers.relations && <div className="export-relation-choice">
                <label><input type="radio" name="image-relations" checked={imgRelationScope === "focus" && imageScope === "current" && imgVersion === "reviewed" && !!selectedRelationId} disabled={imageScope !== "current" || imgVersion !== "reviewed" || !selectedRelationId} onChange={() => setImgRelationScope("focus")} />仅当前关系 {imageScope === "current" && imgVersion === "reviewed" && selectedRelationId ? selectedRelationId : "（需当前样本的复核版关系）"}</label>
                <label><input type="radio" name="image-relations" checked={imgRelationScope === "all" || imageScope !== "current" || imgVersion !== "reviewed" || !selectedRelationId} onChange={() => setImgRelationScope("all")} />全部关系</label>
              </div>}
              <p className="hint">聚焦单条关系会用红色实线、参与者序号标出；全部关系适合概览，密集样本可能出现交叉。</p>
              <div className="modal-actions">
                <button className="primary" disabled={exportingImg || imageIds.length === 0} onClick={() => void doExportImages()}>
                  {exportingImg ? "导出中…" : "导出图片"}
                </button>
              </div>
              {lastImageExport && <div className="image-export-result" role="status">
                <strong>最近一次导出：{lastImageExport.files.length} 张图片</strong>
                <span>保存目录</span>
                <code title={lastImageExport.dir}>{lastImageExport.dir}</code>
                <div className="image-export-result-actions">
                  <button type="button" onClick={() => void openImageExport()}>打开文件夹</button>
                  <button type="button" onClick={() => {
                    void navigator.clipboard.writeText(lastImageExport.dir)
                      .then(() => toast("已复制图片目录", "success"))
                      .catch(() => toast("复制失败，请选中上方路径手动复制", "error"));
                  }}>复制路径</button>
                </div>
                <small>{lastImageExport.files.map((file) => file.split(/[\\/]/).pop()).join("、")}</small>
                {lastImageExport.skipped.length > 0 && <small>跳过 {lastImageExport.skipped.length} 个样本；请检查对应识别结果。</small>}
              </div>}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
