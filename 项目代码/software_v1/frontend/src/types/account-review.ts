import type { Action } from './enums';
import type { DetectionRecordQuery } from './record';

export type RiskLevel = 'low' | 'medium' | 'high' | 'unknown';
export type ReviewDecision = 'approved' | 'rejected';

export interface AccountDecisionInput {
  decision: ReviewDecision;
  action: Action;
  note: string;
}

export interface AccountDecision extends AccountDecisionInput {
  reviewer_id: number;
  reviewed_at: string;
}

export interface AccountQueueItem {
  user_key: string;
  result_id: number;
  score: number;
  risk_level: RiskLevel;
  record_count: number;
  created_at: string;
  decision: AccountDecision | null;
}

export interface AccountQueuePage {
  items: AccountQueueItem[];
  total: number;
  candidate_accounts: number;
  candidate_records: number;
}

export type AccountQueueQuery = Pick<DetectionRecordQuery, 'page' | 'page_size' | 'keyword' | 'date_from' | 'date_to'> & {
  review_status?: 'pending' | 'decided';
};
