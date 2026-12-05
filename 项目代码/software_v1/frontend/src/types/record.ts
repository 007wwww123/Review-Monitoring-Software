import type { Action, Authenticity, BehaviorType, RiskSource, SemanticType } from './enums';

import type { RiskLevel } from './account-review';

export interface DetectionRecordItem {
  result_id: number;
  task_id: string;
  review_id?: string;
  user_key: string;
  product_id: string;
  text_excerpt: string;
  authenticity: Authenticity;
  confidence: number;
  semantic_type: SemanticType;
  behavior_type: BehaviorType;
  risk_source: RiskSource;
  action: Action;
  model_version: string;
  /** 评论发生日期（来自源数据，YYYY-MM-DD）；旧后端可能没有该字段 */
  review_date?: string | null;
  data_source: 'mock' | 'proxy_task' | 'real_model';
  is_mock: boolean;
  is_proxy_task: boolean;
  risk_level?: RiskLevel;
  created_at: string;
}

export interface DetectionRecordQuery {
  page: number;
  page_size: number;
  keyword?: string;
  authenticity?: Authenticity;
  action?: Action;
  date_from?: string;
  date_to?: string;
}

export interface DetectionRecordListResponse {
  items: DetectionRecordItem[];
  total: number;
  page: number;
  page_size: number;
}
