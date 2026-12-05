import type { RiskLevel } from './account-review';
import type { Action, Authenticity, BehaviorType, RiskSource, SemanticType, TaskStatus } from './enums';
import type { AccountRisk, AccountRiskExplanation, Explanation } from './explanation';

export interface BehaviorHistoryItem { review_id?: string; prod_id: string; rating: number; date: string; text: string }
export interface SingleDetectionRequest { review_id?: string; user_id: string; prod_id: string; rating: number; date: string; text: string; behavior_history?: BehaviorHistoryItem[] }
export interface BatchDetectionRequest { items: SingleDetectionRequest[] }
export interface DetectionSubmitResponse { task_id: string; status: TaskStatus; created_at: string }
export interface DetectionResultSummary {
  result_id: number;
  review_id?: string;
  authenticity: Authenticity;
  confidence: number;
  semantic_type: SemanticType;
  behavior_type: BehaviorType;
  risk_source: RiskSource;
  action: Action;
  model_version: string;
  account_risk?: AccountRisk | null;
}
export interface SingleDetectionResponse { task: DetectionSubmitResponse; result: DetectionResultSummary }
export interface DetectionResultResponse {
  result_id: number;
  task_id: string;
  review_id: string | null;
  user_key: string | null;
  product_id: string | null;
  text_excerpt: string;
  authenticity: Authenticity;
  confidence: number;
  semantic_type: SemanticType;
  behavior_type: BehaviorType;
  risk_source: RiskSource;
  action: Action;
  model_version: string;
  explanation: Explanation | AccountRiskExplanation | null;
  risk_level?: RiskLevel;
  created_at: string;
}
