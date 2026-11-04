import { api } from "../api";
import { useStore } from "../store";
import { useEffect, useState } from "react";

const STAGE_TEXT: Record<string, string> = {
  preparing: "准备双图与规则",
  combined: "一次识别：要素、属性与关系",
  instances: "第1/2步：要素与属性",
  relations: "第2/2步：参与关系（已有要素框）",
  validating: "结果已返回，正在本地校验",
};

const ITEM_STATUS_TEXT: Record<string, string> = {
  queued: "队列中",
  running: "运行中",
  done: "待复核",
  attention: "需纠正",
  failed: "失败",
  skipped: "跳过",
};

const RUN_STATUS_TEXT: Record<string, string> = {
  queued: "排队中",
  running: "运行中",
  paused: "已暂停",
  done: "已完成",
  failed: "失败",
  cancelled: "已取消",
};

export function RunPanel() {
  const runInfo = useStore((s) => s.runInfo);
  const runId = useStore((s) => s.runId);
  const runAction = useStore((s) => s.runAction);
  const refreshRun = useStore((s) => s.refreshRun);
  const connectRunEvents = useStore((s) => s.connectRunEvents);
  const scanQuiet = useStore((s) => s.scanQuiet);
  const toast = useStore((s) => s.toast);
  const dismissRunPanel = useStore((s) => s.dismissRunPanel);
  const [now, setNow] = useState(Date.now());
  const running = runInfo?.items.some(it => it.status === "running");
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [running]);

  const retry = async (sampleId: string) => {
    const mode = runInfo?.params.pipeline_mode === "two_step" ? "本运行采用两步配置：已通过的第一步会复用，仅继续未完成步骤。若要一次完成，请在清单重新开始识别。" : "本运行采用一次识别要素、属性与关系。";
    if(runInfo?.params.model!=='qwen3.7-plus'){toast('旧批次模型未获授权，请用 qwen3.7-plus 新建任务','error');return;}
    if (!runId || !window.confirm(`调用模型：${runInfo.params.model}\n${mode}\n重新请求会再次产生 API 费用，确定重试？`)) return;
    try {
      await api.retryRunItem(runId, sampleId);
      connectRunEvents(runId);
      await refreshRun();
      await scanQuiet();
      toast(`已重试 ${sampleId}`, "success");
    } catch (e) {
      toast(`重试失败：${(e as Error).message}`, "error");
    }
  };

  if (!runId) return null;

  return (
    <section className="panel run-panel">
      <div className="run-panel-heading"><h4>运行进度 {runInfo ? `（${RUN_STATUS_TEXT[runInfo.status] ?? runInfo.status}）` : ""}</h4>
        <button type="button" onClick={dismissRunPanel} aria-label="关闭运行进度">关闭 ×</button></div>
      <p><strong>模型：{String(runInfo?.params.model||'读取中')}</strong></p>
      {runInfo?.params.pipeline_mode === "two_step" && <p className="hint">此运行沿用两步配置；新识别默认一次完成。重试仍使用本运行配置。</p>}
      {runInfo && (
        <>
          <div className="progress-bar">
            <div
              className="progress-fill"
              style={{
                width: `${
                  runInfo.progress.total > 0
                    ? ((runInfo.progress.done + runInfo.progress.failed + runInfo.progress.attention + runInfo.progress.skipped) /
                        runInfo.progress.total) *
                      100
                    : 0
                }%`,
              }}
            />
          </div>
          <p>
            共 {runInfo.progress.total} 项，待复核 {runInfo.progress.done}，需纠正 {runInfo.progress.attention}，失败{" "}
            {runInfo.progress.failed}
          </p>
          <ul className="run-items">
            {runInfo.items.map((it) => (
              <li key={it.sample_id}>
                <span>{it.sample_id}</span>
                <span className={`state-badge ri-${it.status}`}>
                  {ITEM_STATUS_TEXT[it.status] ?? it.status}
                </span>
                {it.status === "running" && <span className="run-stage">{STAGE_TEXT[it.stage ?? ""] ?? "等待模型返回"}{it.stage_started_at && ` · ${Math.max(0, Math.floor((now - Date.parse(it.stage_started_at)) / 1000))}秒`}</span>}
                {it.error && <span className="run-item-error"> {it.error}</span>}
                {it.status === "failed" && (
                  <button disabled={runInfo.params.model!=='qwen3.7-plus'} onClick={() => void retry(it.sample_id)}>重试</button>
                )}
              </li>
            ))}
          </ul>
          <div className="btn-row">
            <button
              disabled={runInfo.status !== "running" && runInfo.status !== "queued"}
              onClick={() => void runAction("pause")}
            >
              暂停
            </button>
            <button disabled={runInfo.status !== "paused"||runInfo.params.model!=='qwen3.7-plus'} onClick={() => void runAction("resume")}>
              恢复
            </button>
            <button
              disabled={
                runInfo.status === "done" ||
                runInfo.status === "cancelled" ||
                runInfo.status === "failed"
              }
              onClick={() => void runAction("cancel")}
            >
              取消
            </button>
          </div>
        </>
      )}
    </section>
  );
}
