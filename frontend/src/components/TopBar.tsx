import {getReviewNavigation, nextReviewId} from '../reviewNavigation';
import {useStore} from '../store';

export function TopBar() {
  const s = useStore();
  const complete = async () => {
    if (!s.workDoc || !s.currentSampleId) return;
    const ids = getReviewNavigation(), current = s.currentSampleId;
    useStore.setState({sampleStatus: 'confirmed', dirty: true});
    if (await useStore.getState().saveReview(false, false, true)) {
      if (useStore.getState().dirty) {
        useStore.getState().toast('保存期间有新修改，请核对后再次通过');
        return;
      }
      await useStore.getState().scanQuiet();
      const stages = Object.fromEntries(useStore.getState().samples.map(p => [p.sample_id, p.review_stage]));
      const next = nextReviewId(ids, current, stages);
      if (next) await useStore.getState().openSample(next);
      else useStore.getState().toast('当前列表已完成二次复核', 'success');
    }
  };


  return <>
    <header className="workspace-header">
      <strong className="workspace-brand"><img src="/logo.png" alt=""/>LCY 样本识别器</strong>
      <nav aria-label="工作模式">
        <button className={s.appMode === 'review' ? 'active' : ''} onClick={() => s.setAppMode('review')}>样本复核工作台</button>
        <button className={s.appMode === 'team' ? 'active' : ''} onClick={() => s.setAppMode('team')}>团队分工与回收</button>
        <button className={s.appMode === 'manage' ? 'active' : ''} onClick={() => s.setAppMode('manage')}>预识别与数据管理</button>
      </nav>
      {s.appMode === 'manage' && <button className="active-model" onClick={() => s.setSettingsOpen(true)}>模型：{s.configForm?.model || s.project?.config.model || '读取中'}</button>}
      {s.appMode === 'review' && <div className="review-save">
        <span role="status">{s.saving ? '保存中' : s.dirty ? '待保存' : '已保存'}</span>
        <button data-second-review disabled={!s.workDoc || !s.detail?.latest_response || s.saving}
          onClick={() => void complete()}>✓ 二次复核通过</button>
      </div>}
    </header>

  </>;
}
