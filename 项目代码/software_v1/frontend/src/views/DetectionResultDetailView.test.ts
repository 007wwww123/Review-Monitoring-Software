import { flushPromises, mount } from '@vue/test-utils';
import { HttpResponse, http } from 'msw';
import { createMemoryHistory, createRouter } from 'vue-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { saveSession } from '../auth';
import { server } from '../mocks/server';
import DetectionResultDetailView from './DetectionResultDetailView.vue';

async function mountDetail(resultId = 3001, query = '') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/review', component: { template: '<div />' } },
      { path: '/results', component: { template: '<div />' } },
      { path: '/results/:resultId', component: DetectionResultDetailView },
    ],
  });
  await router.push(`/results/${resultId}${query}`);
  await router.isReady();
  const wrapper = mount(DetectionResultDetailView, { global: { plugins: [router] } });
  await flushPromises();
  return wrapper;
}

describe('DetectionResultDetailView', () => {
  beforeEach(() => {
    const NativeURL = URL;
    class TestURL extends NativeURL {
      static createObjectURL = vi.fn(() => 'blob:test');
      static revokeObjectURL = vi.fn();
    }
    vi.stubGlobal('URL', TestURL);
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('renders fixed semantic and behavior label order with insufficient evidence', async () => {
    const wrapper = await mountDetail(3001);
    expect(wrapper.findAll('.radar .label').map((label) => label.text())).toEqual([
      '真实语义82.0%', '误导性8.0%', '夸张性6.0%', '广告性4.0%',
    ]);
    expect(wrapper.findAll('.behavior-card .score-row').map((row) => row.text())).toEqual([
      '行为正常0.0%', '评论操纵0.0%', '群体操纵0.0%', '机器行为0.0%', '行为证据不足100.0%',
    ]);
    expect(wrapper.text()).toContain('该状态不能解释为用户行为正常');
    expect(wrapper.get('.node.behavior').text()).toContain('证据不足');
    expect(wrapper.findAll('.limitations li')).toHaveLength(4);
  });

  it('does not invent evidence when Explanation is absent', async () => {
    const wrapper = await mountDetail(3005);
    expect(wrapper.text()).toContain('解释数据不可用');
    expect(wrapper.find('.radar').exists()).toBe(false);
    expect(wrapper.find('.flow-card').exists()).toBe(false);
  });

  it('creates a task report and downloads JSON and CSV', async () => {
    const wrapper = await mountDetail();
    await wrapper.get('.report-create').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('报告已生成');
    const buttons = wrapper.findAll('.report-downloads button');
    await buttons[0].trigger('click');
    await flushPromises();
    await buttons[1].trigger('click');
    await flushPromises();
    expect(URL.createObjectURL).toHaveBeenCalledTimes(2);
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalledTimes(2);
  });

  it.each([
    [401, '登录状态已过期'],
    [503, '结果服务暂不可用'],
  ])('shows API error status %s', async (status, message) => {
    server.use(http.get('/api/v1/results/:resultId', () => HttpResponse.json({ detail: message }, { status })));
    const wrapper = await mountDetail();
    expect(wrapper.text()).toContain(message);
    expect(wrapper.text()).toContain('重新加载');
  });

  it('shows the dedicated 404 state', async () => {
    const wrapper = await mountDetail(9999);
    expect(wrapper.text()).toContain('未找到该检测结果');
  });

  it('keeps result content visible when report generation fails', async () => {
    server.use(http.post('/api/v1/reports', () => HttpResponse.json({ detail: '报告服务暂不可用' }, { status: 503 })));
    const wrapper = await mountDetail();
    await wrapper.get('.report-create').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('报告服务暂不可用');
    expect(wrapper.text()).toContain('评论与结论');
  });

  it('shows verdict, process and evidence modules on one page', async () => {
    const wrapper = await mountDetail();
    for (const selector of ['.verdict-card', '.summary-card', '.flow-card', '.semantic-card', '.behavior-card', '.fusion-card', '.limitations-card']) {
      expect(wrapper.find(selector).exists()).toBe(true);
    }
    expect(wrapper.get('.facts').text()).toContain('商品标识');
    expect(wrapper.get('.facts').text()).toContain('检测时间');
    expect(wrapper.find('.gauge').exists()).toBe(true);
    expect(wrapper.find('.donut').exists()).toBe(true);
  });
});

it('saves and reloads D3 account recognition from the same detail route', async () => {
  let saved: Record<string, unknown> | null = null;
  server.use(
    http.get('/api/v1/results/4321', () => HttpResponse.json({
      result_id: 4321, task_id: 'demo-task', review_id: 'demo-review', user_key: 'demo-account',
      authenticity: 'fake', confidence: 0.9, risk_level: 'medium', action: 'review',
      model_version: 'd3-hollenbeck-test', created_at: '2026-12-05T00:00:00',
      explanation: {
        schema_version: 'explanation.d3',
        account_risk: { score: 0.9, threshold: 0.8, flagged: true, base_score: 0.89, product_logit_adjustment: 0.1, source: 'test' },
        limitations: [],
      },
    })),
    http.get('/api/v1/results/4321/account-review', () => HttpResponse.json(saved)),
    http.put('/api/v1/results/4321/account-review', async ({ request }) => {
      saved = { ...await request.json() as object, reviewer_id: 2, reviewed_at: '2026-12-05T00:00:00' };
      return HttpResponse.json(saved);
    }),
  );
  saveSession({ user_id: 2, username: 'reviewer', role: 'reviewer', access_token: 'test', expires_at: '', token_type: 'bearer' });
  try {
    const wrapper = await mountDetail(4321, '?from=review');
    expect(wrapper.get('.verdict-card').text()).toContain('风险等级 · 中');
    expect(wrapper.get('a[href="/review"]').text()).toContain('返回列表');
    expect(wrapper.find('.fusion-card').exists()).toBe(false);
    const [decision, action] = wrapper.findAll('.review-fields select');
    await decision.setValue('rejected');
    await action.setValue('block');
    await wrapper.get('.review-fields textarea').setValue('人工审核备注');
    await wrapper.get('form:has(.review-fields)').trigger('submit');
    await flushPromises();
    expect(saved).toMatchObject({ decision: 'rejected', action: 'block', note: '人工审核备注' });
    expect(wrapper.text()).toContain('人工认定已保存');
    wrapper.unmount();
    const reopened = await mountDetail(4321, '?from=review');
    expect(reopened.get('.saved-decision').text()).toContain('人工审核备注');
    expect(reopened.get('.saved-decision').text()).toContain('驳回');
    expect(reopened.get('.verdict-card').text()).toContain('建议人工复核');
    reopened.unmount();
  } finally {
    localStorage.clear();
  }
});
