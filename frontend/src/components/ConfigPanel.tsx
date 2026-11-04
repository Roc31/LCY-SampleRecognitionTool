import { useState } from "react";
import { api } from "../api";
import { useStore } from "../store";

export function ConfigPanel() {
  const configForm = useStore((s) => s.configForm);
  const setConfigForm = useStore((s) => s.setConfigForm);
  const saveConfig = useStore((s) => s.saveConfig);
  const savingConfig = useStore((s) => s.savingConfig);
  const scan = useStore((s) => s.scan);
  const scanning = useStore((s) => s.scanning);
  const toast = useStore((s) => s.toast);
  const [picking, setPicking] = useState<"clean" | "boundary" | null>(null);

  if (!configForm) return null;

  const pickDir = async (which: "clean" | "boundary") => {
    setPicking(which);
    try {
      const r = await api.pickDirectory();
      if (r.path) {
        setConfigForm(which === "clean" ? { clean_dir: r.path } : { boundary_dir: r.path });
      }
    } catch {
      toast("无法打开系统目录选择框，请直接在文本框中粘贴路径", "error");
    } finally {
      setPicking(null);
    }
  };

  const num = (v: string, fallback: number) => {
    const n = Number(v);
    return Number.isFinite(n) ? n : fallback;
  };

  return (
    <section className="panel config-panel">
      <h4>图片目录与识别参数</h4>
      <div className="form-row"><label>识别方式</label><select value={configForm.pipeline_mode??'single'} onChange={e=>setConfigForm({pipeline_mode:e.target.value as 'single'|'two_step'})}><option value="single">一次完成：要素、属性与关系（默认）</option><option value="two_step">两步：实例与属性 → 参与关系（可选）</option></select></div>
      <div className="form-row">
        <label>无边界图目录</label>
        <input
          value={configForm.clean_dir}
          onChange={(e) => setConfigForm({ clean_dir: e.target.value })}
        />
        <button disabled={picking !== null} onClick={() => void pickDir("clean")}>
          {picking === "clean" ? "选择中…" : "浏览…"}
        </button>
      </div>
      <div className="form-row">
        <label>有边界图目录</label>
        <input
          value={configForm.boundary_dir}
          onChange={(e) => setConfigForm({ boundary_dir: e.target.value })}
        />
        <button disabled={picking !== null} onClick={() => void pickDir("boundary")}>
          {picking === "boundary" ? "选择中…" : "浏览…"}
        </button>
      </div>
      <div className="form-row">
        <label>发送图像</label>
        <select
          value={configForm.preprocess.mode}
          onChange={(e) =>
            setConfigForm({
              preprocess: {
                ...configForm.preprocess,
                mode: e.target.value as "original" | "long_edge",
              },
            })
          }
        >
          <option value="original">原图</option>
          <option value="long_edge">长边 {configForm.preprocess.long_edge}</option>
        </select>
        {configForm.preprocess.mode === "long_edge" && (
          <input
            type="number"
            className="num-input"
            value={configForm.preprocess.long_edge}
            onChange={(e) =>
              setConfigForm({
                preprocess: {
                  ...configForm.preprocess,
                  long_edge: num(e.target.value, 2560),
                },
              })
            }
          />
        )}
      </div>
      <div className="form-grid">
        <label>
          随机性（建议 0）
          <input
            type="number"
            step="0.1"
            value={configForm.temperature}
            onChange={(e) => setConfigForm({ temperature: num(e.target.value, 0) })}
          />
        </label>
        <label>
          输出长度上限
          <input
            type="number"
            value={configForm.max_tokens}
            onChange={(e) => setConfigForm({ max_tokens: num(e.target.value, 8192) })}
          />
        </label>
        <label>
          超时（秒）
          <input
            type="number"
            value={configForm.timeout_sec}
            onChange={(e) => setConfigForm({ timeout_sec: num(e.target.value, 180) })}
          />
        </label>
        <label>
          本轮基础调用数上限
          <input
            type="number"
            value={configForm.max_requests_per_run}
            onChange={(e) => setConfigForm({ max_requests_per_run: num(e.target.value, 10) })}
          />
        </label>
      </div>
      <div className="btn-row">
        <button disabled={savingConfig} onClick={() => void saveConfig()}>
          {savingConfig ? "保存中…" : "保存配置"}
        </button>
        <button disabled={scanning} onClick={() => void scan()}>
          {scanning ? "扫描中…" : "保存并扫描"}
        </button>
      </div>
    </section>
  );
}
