import {useState} from 'react';
import {api} from '../api';
import {savePendingReview} from '../prepareClose';
import {useStore} from '../store';

export function ReviewNotesExport({accessToken}: {accessToken: string}) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Awaited<ReturnType<typeof api.exportReviewNotes>> | null>(null);
  const exportNotes = async () => {
    setBusy(true);
    setResult(null);
    try {
      if (!await savePendingReview(useStore)) {
        useStore.getState().toast('当前修改尚未保存，请处理后再导出', 'error');
        return;
      }
      setResult(await api.exportReviewNotes(accessToken));
    } catch (error) {
      useStore.getState().toast(`导出失败：${(error as Error).message}`, 'error');
    } finally {
      setBusy(false);
    }
  };
  return <div className="review-notes-export">
    <button disabled={busy} onClick={() => void exportNotes()}>
      {busy ? '导出中…' : '📋 导出复核随手记汇总 (MD/CSV)'}
    </button>
    {result && <div className="data-export-result" role="status">
      <strong>已导出 {result.count} 个样本的 MD / CSV</strong>
      <code>{result.dir}</code>
      <button onClick={() => void navigator.clipboard.writeText(result.dir)
        .then(() => useStore.getState().toast('已复制目录', 'success'))
        .catch(() => useStore.getState().toast('请选中路径手动复制'))}>复制目录</button>
    </div>}
  </div>;
}
