import type { Action, Authenticity, BehaviorType, RiskSource, SemanticType } from './enums';

export interface AccountRisk {
  score: number; threshold: number; flagged: boolean; base_score: number;
  product_logit_adjustment: number; source: string;
}

export interface AccountRiskExplanation {
  schema_version: 'explanation.d3';
  account_risk: AccountRisk;
  limitations: [string, string, string, string];
}

export interface Explanation {
  schema_version: 'explanation.v2';
  final: { authenticity: Authenticity; confidence: number; fake_probability: number; threshold: number; risk_source: RiskSource; action: Action };
  semantic: { authenticity_scores: Record<'real' | 'fake', number>; scores: Record<'real' | 'misleading' | 'exaggerated' | 'advertising', number>; selected_type: SemanticType };
  behavior: { normality_scores: Record<'normal' | 'abnormal', number>; scores: Record<'normal' | 'review_manipulation' | 'crowdturfing' | 'bot_like' | 'insufficient_evidence', number>; selected_type: BehaviorType; available: boolean; history_length: number; is_proxy_task: boolean };
  fusion: { semantic_weight: number; behavior_weight: number; weight_summary: string };
  evidence: { semantic_evidence_state: string; behavior_evidence_state: string; calibration_state: string };
  limitations: [string, string, string, string];
}
