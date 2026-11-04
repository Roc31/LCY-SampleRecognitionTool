import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { LogEntry } from "../types";

const PAGE_SIZE = 50;

export function LogDialog({ onClose }: { onClose: () => void }) {
  const [items, setItems] = useState<LogEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (p: number) => {
    setLoading(true);
    setError(null);
    try {
      const r = await api.getLogs({ page: p, page_size: PAGE_SIZE });
      setItems(r.items);
      setTotal(r.total);
      setPage(p);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(1);
  }, [load]);

  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
        <h3>操作日志（已脱敏，不含密钥）</h3>
        {error && <p className="warn-text">加载失败：{error}</p>}
        {loading ? (
          <p>加载中…</p>
        ) : (
          <table className="log-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>操作</th>
                <th>样本</th>
                <th>运行</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it, i) => (
                <tr key={i}>
                  <td>{it.time ?? ""}</td>
                  <td>{it.action ?? ""}</td>
                  <td>{it.sample_id ?? ""}</td>
                  <td>{it.run_id ?? ""}</td>
                  <td><details><summary>查看记录</summary><pre className="json-view">{it.detail ?? ""}</pre></details></td>
                </tr>
              ))}
              {items.length === 0 && (
                <tr>
                  <td colSpan={5}>暂无日志</td>
                </tr>
              )}
            </tbody>
          </table>
        )}
        <div className="modal-actions">
          <button disabled={page <= 1} onClick={() => void load(page - 1)}>
            上一页
          </button>
          <span>
            第 {page} / {pages} 页（共 {total} 条）
          </span>
          <button disabled={page >= pages} onClick={() => void load(page + 1)}>
            下一页
          </button>
          <button onClick={onClose}>关闭</button>
        </div>
      </div>
    </div>
  );
}
