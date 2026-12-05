import { computed, ref, shallowRef } from 'vue';
import { ApiError, getDetectionResult, getModelVersions } from '../api/client';
import type { OverviewRecord } from '../api/overview-records';
import { reviewDay } from '../utils/calendar-buckets';

const isAccountModel = (version: string) => version.startsWith('d3-hollenbeck-');

type AccountRiskState = 'loading' | 'account' | 'other' | 'error';
interface AccountEntry { flagged: boolean; date: string | null }

export function useAccountRisk() {
  const state = ref<AccountRiskState>('loading');
  const errorMessage = ref('');
  const activeVersion = ref('');
  const accounts = shallowRef(new Map<string, AccountEntry>());
  const recordCount = ref(0);
  const threshold = ref<number | null>(null);
  const scoredCount = computed(() => accounts.value.size);
  const flaggedCount = computed(() => [...accounts.value.values()].filter((account) => account.flagged).length);
  const belowCount = computed(() => scoredCount.value - flaggedCount.value);
  const flaggedShare = computed(() => scoredCount.value ? flaggedCount.value / scoredCount.value : 0);
  const scopeNote = computed(() => `统计全部 ${recordCount.value} 条评分记录`);

  async function load(allRecords: Promise<readonly OverviewRecord[]>) {
    state.value = 'loading';
    errorMessage.value = '';
    activeVersion.value = '';
    threshold.value = null;
    accounts.value = new Map();
    recordCount.value = 0;
    try {
      const [models, records] = await Promise.all([getModelVersions(), allRecords]);
      activeVersion.value = models.find((model) => model.is_active)?.version ?? '';
      if (!isAccountModel(activeVersion.value)) {
        state.value = 'other';
        return;
      }

      const byUser = new Map<string, AccountEntry>();
      let count = 0;
      let latestId: number | undefined;
      for (const item of records) {
        if (!isAccountModel(item.model_version)) continue;
        count += 1;
        if (item.model_version === activeVersion.value && (latestId === undefined || item.result_id > latestId)) latestId = item.result_id;
        const flagged = item.authenticity === 'fake';
        const date = reviewDay(item.review_date);
        const known = byUser.get(item.user_key);
        if (!known) {
          byUser.set(item.user_key, { flagged, date });
          continue;
        }
        known.flagged ||= flagged;
        if (date && (!known.date || date < known.date)) known.date = date;
      }

      accounts.value = byUser;
      recordCount.value = count;

      // 复核阈值来自当前模型结果的解释字段。
      if (latestId !== undefined) {
        try {
          const detail = await getDetectionResult(latestId);
          if (detail.explanation?.schema_version === 'explanation.d3') threshold.value = detail.explanation.account_risk.threshold;
        } catch { /* 阈值缺失不影响计数 */ }
      }
      state.value = 'account';
    } catch (error) {
      errorMessage.value = error instanceof ApiError ? error.message : '账号级检测情况加载失败，请稍后重试。';
      state.value = 'error';
    }
  }

  return { state, errorMessage, activeVersion, threshold, accounts, scoredCount, flaggedCount, belowCount, flaggedShare, scopeNote, load };
}
