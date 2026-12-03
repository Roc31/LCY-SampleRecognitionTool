import type {PairItem, ReviewStage} from './types';

export function reviewStageOf(sample: Pick<PairItem, 'review_stage'>): ReviewStage {
  return sample.review_stage === 'first_reviewed' || sample.review_stage === 'second_reviewed'
    ? sample.review_stage : 'unreviewed';
}

export function countReviewStages(samples: Pick<PairItem, 'review_stage'>[]) {
  const counts = {unreviewed: 0, first_reviewed: 0, second_reviewed: 0};
  for (const sample of samples) counts[reviewStageOf(sample)]++;
  return counts;
}
