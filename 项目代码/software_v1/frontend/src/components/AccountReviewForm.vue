<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ApiError, getAccountDecision, saveAccountDecision } from '../api/client';
import { getSession } from '../auth';
import { actionLabels, formatDateTime, reviewDecisionLabels } from '../labels';
import type { Action } from '../types';
import type { AccountDecision, ReviewDecision } from '../types/account-review';
import AppCard from './AppCard.vue';

const props = defineProps<{ resultId: number; suggestedAction: Action }>();
const saved = ref<AccountDecision | null>(null);
const decision = ref<ReviewDecision | ''>('');
const action = ref<Action>(props.suggestedAction);
const note = ref('');
const loading = ref(true);
const loaded = ref(false);
const saving = ref(false);
const saveMessage = ref('');
const errorMessage = ref('');
const canEdit = computed(() => ['admin', 'reviewer'].includes(getSession()?.role ?? ''));

async function loadDecision() {
  loading.value = true;
  errorMessage.value = '';
  try {
    saved.value = await getAccountDecision(props.resultId);
    decision.value = saved.value?.decision ?? '';
    action.value = saved.value?.action ?? props.suggestedAction;
    note.value = saved.value?.note ?? '';
    loaded.value = true;
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : '人工认定加载失败。';
  } finally {
    loading.value = false;
  }
}

async function saveDecision() {
  if (!loaded.value || !canEdit.value || !decision.value || saving.value) return;
  saving.value = true;
  saveMessage.value = '';
  errorMessage.value = '';
  try {
    saved.value = await saveAccountDecision(props.resultId, { decision: decision.value, action: action.value, note: note.value });
    note.value = saved.value.note;
    saveMessage.value = '人工认定已保存';
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : '保存人工认定失败，请重试。';
  } finally {
    saving.value = false;
  }
}

onMounted(loadDecision);
</script>

<template>
  <AppCard title="账号人工认定" subtitle="记录审核员对该账号的判断与最终处置。模型分数仅作辅助审核建议。">
    <p v-if="loading" role="status" class="muted">正在读取人工认定…</p>
    <div v-if="errorMessage" role="alert" class="alert-bar">
      {{ errorMessage }}
      <button v-if="!loaded && !loading" type="button" class="btn small" @click="loadDecision">重试</button>
    </div>
    <template v-if="loaded">
      <dl v-if="saved" class="saved-decision">
        <div><dt>已保存认定</dt><dd>{{ reviewDecisionLabels[saved.decision] }}</dd></div>
        <div><dt>最终处置</dt><dd>{{ actionLabels[saved.action] }}</dd></div>
        <div><dt>审核员编号</dt><dd class="num">{{ saved.reviewer_id }}</dd></div>
        <div><dt>认定时间</dt><dd class="num">{{ formatDateTime(saved.reviewed_at) }}</dd></div>
        <div class="saved-note"><dt>认定备注</dt><dd>{{ saved.note || '无' }}</dd></div>
      </dl>
      <p v-else class="review-pending"><span class="tag warn">未认定</span></p>
      <form v-if="canEdit" @submit.prevent="saveDecision">
        <fieldset :disabled="saving" class="review-fields">
          <label class="ui-field">
            <span>人工认定</span>
            <select v-model="decision" class="ui-input" required>
              <option disabled value="">请选择</option>
              <option v-for="(label, value) in reviewDecisionLabels" :key="value" :value="value">{{ label }}</option>
            </select>
          </label>
          <label class="ui-field">
            <span>处置决定</span>
            <select v-model="action" class="ui-input">
              <option v-for="(label, value) in actionLabels" :key="value" :value="value">{{ label }}</option>
            </select>
          </label>
          <label class="ui-field note-field">
            <span>审核备注</span>
            <textarea v-model="note" class="ui-input" rows="2" maxlength="1000" placeholder="可填写认定依据或处置说明"></textarea>
          </label>
          <div class="review-submit">
            <button type="submit" class="btn primary" :disabled="!decision">{{ saving ? '保存中…' : '保存认定' }}</button>
            <span v-if="saveMessage" role="status" class="tag ok">{{ saveMessage }}</span>
          </div>
        </fieldset>
      </form>
    </template>
  </AppCard>
</template>

<style scoped>
.review-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 16px; margin: 0; padding: 0; border: 0; }
.note-field, .review-submit, .saved-note { grid-column: 1 / -1; }
.note-field textarea { height: auto; min-height: 60px; padding: 8px 12px; resize: vertical; }
.review-submit { display: flex; align-items: center; gap: 12px; }
.saved-decision { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 10px 16px; margin: 0 0 16px; padding: 12px 16px; border-radius: var(--radius-control); background: var(--color-surface-muted); }
.saved-decision dt { font-size: 12px; color: var(--color-text-muted); }
.saved-decision dd { margin: 4px 0 0; font-size: 14px; white-space: pre-wrap; overflow-wrap: anywhere; }
.review-pending { margin: 0 0 12px; }
</style>
