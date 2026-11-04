import { useState } from "react";
import { api, ApiError } from "../api";
import { useStore } from "../store";
import { ConfigPanel } from "./ConfigPanel";
import { LogDialog } from "./LogDialog";

const ENTRIES = [
  { label: "阿里云百炼新入口（默认）", url: "https://maas.qianwenaiapi.com/compatible-mode/v1" },
  { label: "阿里云百炼旧入口", url: "https://dashscope.aliyuncs.com/compatible-mode/v1" },
  { label: "自定义…", url: "__custom__" },
];

export function ManagementTools() {
  const project = useStore((s) => s.project);
  const configForm = useStore((s) => s.configForm);
  const setConfigForm = useStore((s) => s.setConfigForm);
  const saveConfig = useStore((s) => s.saveConfig);
  const savingConfig = useStore((s) => s.savingConfig);
  const toast = useStore((s) => s.toast);
  const loadProject = useStore((s) => s.loadProject);

  const settingsOpen=useStore(s=>s.settingsOpen),setSettingsOpen=useStore(s=>s.setSettingsOpen);
  const [remember, setRemember] = useState(true);
  const samples = useStore((s) => s.samples);
  const [apiKey, setApiKey] = useState("");
  const [entryChoice, setEntryChoice] = useState<string>(ENTRIES[0].url);
  const [customUrl, setCustomUrl] = useState("");
  const [testOpen, setTestOpen] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<string | null>(null);
  const [logsOpen, setLogsOpen] = useState(false);
  const [keySaving, setKeySaving] = useState(false);

  if (!project || !configForm) return null;

  const currentUrl = configForm.base_url;
  const selectValue = ENTRIES.some((e) => e.url === currentUrl) ? currentUrl : "__custom__";

  const onEntryChange = (v: string) => {
    setEntryChoice(v);
    if (v === "__custom__") {
      setCustomUrl(currentUrl);
      return;
    }
    if (v !== currentUrl) {
      window.alert(
        "已切换 API 入口。请注意：不同平台 / 地域的 API Key 不能混用，请确认当前密钥与该入口匹配。"
      );
      setConfigForm({ base_url: v });
    }
  };

  const applyCustomUrl = () => {
    if (customUrl.trim()) setConfigForm({ base_url: customUrl.trim() });
  };

  const setKey = async () => {
    if (!apiKey.trim()) {
      toast("请输入 API Key", "error");
      return;
    }
    setKeySaving(true);
    try {
      await api.saveConfig(configForm);
      await api.setCredentials(apiKey.trim(), remember);
      setApiKey("");
      await loadProject();
      toast("密钥已保存", "success");
    } catch (e) {
      toast(`设定密钥失败：${(e as Error).message}`, "error");
    } finally {
      setKeySaving(false);
    }
  };

  const clearKey = async () => {
    setKeySaving(true);
    try {
      await api.setCredentials(null);
      await loadProject();
      toast("已删除保存的密钥（若配置了环境变量，仍可使用环境变量）", "success");
    } catch (e) {
      toast(`清空密钥失败：${(e as Error).message}`, "error");
    } finally {
      setKeySaving(false);
    }
  };

  const doTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      await api.saveConfig(configForm);
      const r = await api.testConnection();
      if (r.ok) {
        setTestResult(`连接成功：模型 ${r.model}，耗时 ${r.latency_ms} ms`);
      } else {
        setTestResult(`连接失败（${r.error_class}）：${r.detail}`);
      }
    } catch (e) {
      const err = e as ApiError;
      setTestResult(`连接测试未发起或失败：${err.message}`);
    } finally {
      setTesting(false);
    }
  };

  const cred = project.credentials;

  return (
    <header className="topbar">
      <div className="topbar-left">
        <span className="brand-mark">徽</span><div><span className="app-title">LCY的样本识别器</span></div>
        <span className="dict-version" title={project.dictionary.sha256}>
          字典版本 {project.dictionary.version}（O目录 {project.dictionary.object_count}／T要素{" "}
          {project.dictionary.type_count}／属性 {project.dictionary.attribute_count}）
        </span>
      </div>
      <div className="topbar-right">
        <span className="top-stat"><b>{samples.length}</b> 个样本</span>
        <span className="top-stat"><b>{samples.filter(s => s.run_state === "done" || s.run_state === "attention").length}</b> 待复核</span>
        <span className={`cred-badge ${cred.configured ? "ok" : "warn"}`}>{cred.configured ? "● 密钥已就绪" : "○ 请设置密钥"}</span>
        <button onClick={() => setSettingsOpen(true)}>设置与图片目录</button>
        <button onClick={() => setLogsOpen(true)}>运行日志</button>
      </div>
      {settingsOpen && <div className="modal-mask" onClick={() => setSettingsOpen(false)}>
      <div className="modal settings-modal" onClick={e => e.stopPropagation()}>
      <div className="dialog-heading"><div><h3>设置与图片目录</h3><p className="hint">配置保存在本机，下次打开自动恢复。修改目录后点击保存并扫描。</p></div><button onClick={() => setSettingsOpen(false)}>关闭</button></div>
      <div className="connection-settings">
        <label>
          API 入口
          <select value={selectValue} onChange={(e) => onEntryChange(e.target.value)}>
            {ENTRIES.map((e) => (
              <option key={e.url} value={e.url}>
                {e.label}
              </option>
            ))}
          </select>
        </label>
        {(entryChoice === "__custom__" || selectValue === "__custom__") && (
          <>
            <input
              className="url-input"
              placeholder="自定义 Base URL"
              value={customUrl}
              onChange={(e) => setCustomUrl(e.target.value)}
            />
            <button onClick={applyCustomUrl}>应用</button>
          </>
        )}
        <label>
          模型
          <input
            className="model-input"
            value={configForm.model}
            onChange={(e) => setConfigForm({ model: e.target.value })}
          />
        </label>
        <label>
          API Key
          <input
            type="password"
            placeholder="不显示已存密钥"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
          />
        </label>
        <label className="inline-check"><input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)} />在此 Windows 账户加密记住密钥</label>
        <button disabled={keySaving} onClick={() => void setKey()}>
          保存密钥
        </button>
        <button disabled={keySaving} onClick={() => void clearKey()}>
          删除保存的密钥
        </button>
        <span className={`cred-badge ${cred.configured ? "ok" : "warn"}`}>
          {cred.configured ? (cred.remembered ? "已加密保存" : "本次会话或环境变量") : "未配置密钥"}
        </span>
        <button onClick={() => setTestOpen(true)}>连接测试</button>
        <button disabled={savingConfig} onClick={() => void saveConfig()}>
          {savingConfig ? "保存中…" : "保存配置"}
        </button>
        {cred.error && <p className="err-text">{cred.error}</p>}
      </div>
      <ConfigPanel />
      </div></div>}

      {testOpen && (
        <div className="modal-mask" onClick={() => setTestOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3>连接测试</h3>
            <p>
              连接测试将使用当前配置的入口与模型发起<b>一次最小收费请求</b>
              （会产生少量 API 费用）。是否继续？
            </p>
            {!cred.configured && <p className="warn-text">当前未配置 API Key，后端将拒绝发起请求。</p>}
            {testResult && <pre className="test-result">{testResult}</pre>}
            <div className="modal-actions">
              <button disabled={testing} onClick={() => void doTest()}>
                {testing ? "测试中…" : "确认并发起测试"}
              </button>
              <button onClick={() => setTestOpen(false)}>关闭</button>
            </div>
          </div>
        </div>
      )}

      {logsOpen && <LogDialog onClose={() => setLogsOpen(false)} />}
    </header>
  );
}
