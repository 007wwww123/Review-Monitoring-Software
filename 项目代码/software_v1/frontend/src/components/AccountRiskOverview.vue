<script setup lang="ts">
// 概览页「账号检测总体情况」：只统计 D3 账号级评分结果，不与评论级记录混算。
import { AlertCircle, ArrowRight, Info, RefreshCw } from 'lucide-vue-next';
import type { useAccountRisk } from '../composables/useAccountRisk';
import AppCard from './AppCard.vue';
import { percent } from '../labels';

const { risk } = defineProps<{ risk: ReturnType<typeof useAccountRisk> }>();
const emit = defineEmits<{ retry: [] }>();
const { state, errorMessage, activeVersion, threshold, scoredCount, flaggedCount, belowCount, flaggedShare, scopeNote } = risk;
</script>

<template>
  <AppCard title="账号检测总体情况" subtitle="D3 账号级演示 · Hollenbeck 验证集冻结快照" class="account-card">
    <template #extra><span class="tag dot" :class="state === 'account' ? 'ok' : 'warn'">{{ state === 'account' ? '账号级演示' : state === 'other' ? '当前不是账号级演示' : state === 'loading' ? '加载中' : '加载失败' }}</span></template>

    <div v-if="state === 'loading'" class="empty-hint"><span class="spinner dark"></span>正在统计账号级评分…</div>

    <div v-else-if="state === 'error'" class="alert-bar" role="alert">
      <AlertCircle :size="16" />{{ errorMessage }}
      <button type="button" class="btn small retry" @click="emit('retry')"><RefreshCw :size="14" />重新加载</button>
    </div>

    <div v-else-if="state === 'other'" class="empty-hint other">
      <Info :size="16" />
      <span>当前不是账号级演示：正在使用的检测模型是 <b class="num">{{ activeVersion || '未知' }}</b>，按单条评论检测。本卡片只统计 D3 账号级评分，不使用评论级记录，因此没有数据。</span>
    </div>

    <div v-else-if="!scoredCount" class="empty-hint">
      暂无账号级评分记录。
      <RouterLink to="/detections/single" class="link">去做一次单条检测<ArrowRight :size="13" /></RouterLink>
    </div>

    <template v-else>
      <div class="metrics">
        <div class="metric">
          <span class="metric-label">已评分账号</span>
          <strong class="num">{{ scoredCount }}</strong>
          <small>同一账号重复提交只计一次</small>
        </div>
        <div class="metric flagged">
          <span class="metric-label"><i></i>超过复核阈值</span>
          <strong class="num">{{ flaggedCount }}</strong>
          <small class="num">占已评分账号 {{ percent(flaggedShare) }} · <RouterLink to="/review" class="link">进入待复核队列</RouterLink></small>
        </div>
        <div class="metric below">
          <span class="metric-label"><i></i>低于复核阈值</span>
          <strong class="num">{{ belowCount }}</strong>
          <small>未超过阈值，不等于账号行为正常</small>
        </div>
        <div class="metric">
          <span class="metric-label">复核阈值</span>
          <strong class="num">{{ threshold === null ? '—' : threshold.toFixed(4) }}</strong>
          <small>冻结工作点，账号风险分数 ≥ 阈值时建议人工复核</small>
        </div>
      </div>

      <div class="share" role="img" :aria-label="`超过阈值 ${flaggedCount} 个账号，低于阈值 ${belowCount} 个账号`">
        <span class="share-flagged" :style="{ width: `${flaggedShare * 100}%` }"></span>
      </div>

      <p class="note">
        <Info :size="14" />
        <span>{{ scopeNote }}。评分对象是账号（reviewer），使用 Hollenbeck 验证集冻结快照，请求中的评论文本、评分、商品和行为历史不参与评分。账号风险分数是辅助审核建议，不表示某条评论为假，也不替代人工认定；不在快照内的账号无法评分，不代表账号正常。</span>
      </p>
    </template>
  </AppCard>
</template>

<style scoped>
.account-card { margin-bottom: 16px; }
.retry { margin-left: auto; }
.empty-hint.other { display: flex; align-items: flex-start; justify-content: flex-start; gap: 8px; text-align: left; color: var(--color-text-secondary); }
.empty-hint.other > svg { flex: none; margin-top: 3px; color: var(--color-primary); }
.link { display: inline-flex; align-items: center; gap: 2px; color: var(--color-primary); text-decoration: none; }
.link:hover { color: var(--color-primary-hover); }

.metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; }
.metric { display: flex; flex-direction: column; gap: 4px; padding: 14px 16px; border-radius: 8px; background: var(--color-surface-muted); }
.metric-label { display: flex; align-items: center; gap: 6px; color: var(--color-text-secondary); font-size: 14px; }
.metric-label i { width: 8px; height: 8px; border-radius: 2px; }
.metric.flagged .metric-label i { background: var(--color-warn); }
.metric.below .metric-label i { background: var(--color-primary); }
.metric strong { font-size: 28px; font-weight: 600; line-height: 36px; }
.metric.flagged strong { color: var(--color-warn); }
.metric small { color: var(--color-text-muted); font-size: 12px; line-height: 18px; }

.share { height: 8px; margin: 16px 0 12px; overflow: hidden; border-radius: 4px; background: var(--color-primary); }
.share-flagged { display: block; height: 100%; background: var(--color-warn); }

.note { display: flex; gap: 8px; margin: 0; color: var(--color-text-muted); font-size: 12px; line-height: 20px; }
.note > svg { flex: none; margin-top: 3px; }

@media (max-width: 1120px) { .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 640px) { .metrics { grid-template-columns: 1fr; } }
</style>
