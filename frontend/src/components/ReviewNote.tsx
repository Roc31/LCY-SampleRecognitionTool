import type {FocusEvent} from 'react';
import {savePendingReview} from '../prepareClose';
import {useStore} from '../store';

export function ReviewNote() {
  const value = useStore(s => s.statusReason);
  const disabled = useStore(s => !s.workDoc || s.openingSample);
  const saveNote = (event: FocusEvent<HTMLTextAreaElement>) => {
    if (event.relatedTarget instanceof Element && event.relatedTarget.closest('[data-second-review]')) return;
    void savePendingReview(useStore);
  };
  return <div className="review-quick-note">
    <label htmlFor="review-note">📝 字典/复核随手记</label>
    <textarea id="review-note" aria-label="字典/复核随手记" rows={4}
      placeholder="记录本图发现的字典缺项、关系遗漏或待优化点…"
      value={value} disabled={disabled}
      onChange={event => useStore.getState().setStatusReason(event.target.value)}
      onBlur={saveNote}/>
  </div>;
}
