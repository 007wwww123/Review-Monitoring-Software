import { flushPromises, mount } from '@vue/test-utils';
import { HttpResponse, http } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from '../mocks/server';
import type { DetectionRecordItem } from '../types';
import { getOverviewRecords } from '../api/overview-records';
import { useAccountRisk } from '../composables/useAccountRisk';
import AccountRiskOverview from './AccountRiskOverview.vue';

const RouterLink = { props: ['to'], template: '<a :href="to"><slot /></a>' };
const D3_VERSION = 'd3-hollenbeck-test000000';

function modelList(version: string) {
  return [{ version, model_name: 'test', tokenizer_name: 'test', config: {}, metrics: null, checkpoint_sha256: 'x', is_active: true, created_at: '2026-12-05T00:00:00Z' }];
}
function record(id: number, user: string, flagged: boolean, version = D3_VERSION): DetectionRecordItem {
  return {
    result_id: id, task_id: `task-${id}`, user_key: user, product_id: 'P', text_excerpt: '占位文本',
    authenticity: flagged ? 'fake' : 'real', confidence: 0.9, semantic_type: 'uncertain', behavior_type: 'insufficient_evidence',
    risk_source: 'uncertain', action: flagged ? 'review' : 'keep', model_version: version,
    data_source: 'real_model', is_mock: false, is_proxy_task: false, created_at: '2026-12-05T04:00:00Z',
  } as DetectionRecordItem;
}
function useBackend(version: string, items: DetectionRecordItem[]) {
  server.use(
    http.get('/api/v1/models', () => HttpResponse.json(modelList(version))),
    http.get('/api/v1/results/:id', () => HttpResponse.json({
      ...items[0], review_id: null, explanation: { schema_version: 'explanation.d3', account_risk: { score: 0.93, threshold: 0.8204679102935399, flagged: true, base_score: 0.9, product_logit_adjustment: 0.3, source: 'test' }, limitations: ['a', 'b', 'c', 'd'] },
    })),
    http.get('/api/v1/results', () => HttpResponse.json({ items, total: items.length, page: 1, page_size: 100 })),
  );
}
async function mountCard() {
  const risk = useAccountRisk();
  const wrapper = mount(AccountRiskOverview, { props: { risk }, global: { stubs: { RouterLink } } });
  const allRecords = getOverviewRecords().then((result) => result.records);
  await Promise.allSettled([allRecords, risk.load(allRecords)]);
  await flushPromises();
  return wrapper;
}

describe('AccountRiskOverview', () => {
  it('counts each scored account once and splits by the review threshold', async () => {
    useBackend(D3_VERSION, [record(1, 'a', true), record(2, 'a', true), record(3, 'b', false), record(4, 'c', false)]);
    const wrapper = await mountCard();
    const values = wrapper.findAll('.metric strong').map((node) => node.text());
    expect(values).toEqual(['3', '1', '2', '0.8205']);
    expect(wrapper.text()).toContain('统计全部 4 条评分记录');
  });

  it('states the account-level boundary and does not claim a review is fake', async () => {
    useBackend(D3_VERSION, [record(1, 'a', true)]);
    const text = (await mountCard()).text();
    expect(text).toContain('评分对象是账号');
    expect(text).toContain('Hollenbeck 验证集冻结快照');
    expect(text).toContain('请求中的评论文本、评分、商品和行为历史不参与评分');
    expect(text).toContain('不表示某条评论为假');
    expect(text).not.toMatch(/语义|门控|行为类型/);
  });

  it('says it is not an account-level demo and ignores comment-level records', async () => {
    useBackend('1.0.0', [record(1, 'a', true, '1.0.0')]);
    const wrapper = await mountCard();
    expect(wrapper.text()).toContain('当前不是账号级演示');
    expect(wrapper.find('.metric').exists()).toBe(false);
  });

  it('only counts account-level records when versions are mixed', async () => {
    useBackend(D3_VERSION, [record(1, 'a', true), record(2, 'old', true, '1.0.0')]);
    const wrapper = await mountCard();
    expect(wrapper.findAll('.metric strong').map((node) => node.text()).slice(0, 3)).toEqual(['1', '1', '0']);
  });

  it('reads every page so a large result set is not cut off at a fixed page count', async () => {
    // 1250 个账号 = 13 页，超过旧实现的 10 页上限；每 10 个账号有 1 个超过阈值
    const all = Array.from({ length: 1250 }, (_, i) => record(i + 1, `user-${i}`, i % 10 === 0));
    const requestedPages: number[] = [];
    server.use(
      http.get('/api/v1/models', () => HttpResponse.json(modelList(D3_VERSION))),
      http.get('/api/v1/results/:id', () => HttpResponse.json({ ...all[0], review_id: null, explanation: null })),
      http.get('/api/v1/results', ({ request }) => {
        const url = new URL(request.url);
        const page = Number(url.searchParams.get('page'));
        const size = Number(url.searchParams.get('page_size'));
        requestedPages.push(page);
        return HttpResponse.json({ items: all.slice((page - 1) * size, page * size), total: all.length, page, page_size: size });
      }),
    );
    const wrapper = await mountCard();
    expect(wrapper.findAll('.metric strong').map((node) => node.text()).slice(0, 3)).toEqual(['1250', '125', '1125']);
    expect(wrapper.text()).toContain('统计全部 1250 条评分记录');
    expect(requestedPages.sort((a, b) => a - b)).toEqual(Array.from({ length: 13 }, (_, index) => index + 1));
  });

  it('shows a retryable error when the service fails', async () => {
    server.use(http.get('/api/v1/models', () => HttpResponse.json({ detail: '服务暂不可用' }, { status: 503 })));
    const wrapper = await mountCard();
    expect(wrapper.text()).toContain('服务暂不可用');
    expect(wrapper.text()).toContain('重新加载');
  });
});
