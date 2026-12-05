import { getDetectionRecords } from './client';
import type { DetectionRecordItem, DetectionRecordListResponse } from '../types';

const PAGE_SIZE = 100;
const CONCURRENCY = 5;

export type OverviewRecord = Pick<DetectionRecordItem,
  'result_id' | 'user_key' | 'model_version' | 'review_date' | 'created_at' | 'authenticity' | 'action' | 'semantic_type' | 'behavior_type'
>;

export async function getOverviewRecords() {
  const first = await getDetectionRecords({ page: 1, page_size: PAGE_SIZE });
  const recent = first.items.slice(0, 5);
  const records: OverviewRecord[] = [];
  const ids = new Set<number>();

  function append(page: DetectionRecordListResponse) {
    if (page.total !== first.total) throw new Error('Result total changed during pagination');
    for (const { result_id, user_key, model_version, review_date, created_at, authenticity, action, semantic_type, behavior_type } of page.items) {
      if (ids.has(result_id)) throw new Error('Duplicate result across pages');
      ids.add(result_id);
      records.push({ result_id, user_key, model_version, review_date, created_at, authenticity, action, semantic_type, behavior_type });
    }
  }

  append(first);
  const pageCount = Math.ceil(first.total / PAGE_SIZE);
  for (let page = 2; page <= pageCount; page += CONCURRENCY) {
    const size = Math.min(CONCURRENCY, pageCount - page + 1);
    const pages = await Promise.all(Array.from({ length: size }, (_, index) =>
      getDetectionRecords({ page: page + index, page_size: PAGE_SIZE }),
    ));
    pages.forEach(append);
  }
  if (records.length !== first.total) throw new Error('Incomplete result pages');
  return { records, recent };
}
