import { flushPromises, mount } from '@vue/test-utils';
import { HttpResponse, http } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from '../mocks/server';
import SystemOverviewView from './SystemOverviewView.vue';

const RouterLink = { props: ['to'], template: '<a :href="to"><slot /></a>' };

async function mountOverview() {
  const wrapper = mount(SystemOverviewView, { global: { stubs: { RouterLink } } });
  await flushPromises();
  return wrapper;
}

describe('SystemOverviewView', () => {
  it('renders sourced summary metrics and recent detail links', async () => {
    const wrapper = await mountOverview();
    expect(wrapper.text()).toContain('检测服务正常');
    expect(wrapper.text()).toContain('检测记录总数26');
    expect(wrapper.text()).toContain('全部 26 条');
    expect(wrapper.text()).not.toContain('最近 100 条');
    expect(wrapper.findAll('.recent-row')).toHaveLength(5);
    expect(wrapper.get('a[href="/results/3001"]').attributes('href')).toBe('/results/3001');
  });

  it('provides both detection shortcuts', async () => {
    const wrapper = await mountOverview();
    expect(wrapper.get('a[href="/detections/single"]').text()).toContain('单条评论检测');
    expect(wrapper.get('a[href="/detections/batch"]').text()).toContain('批量检测任务');
  });

  it('limits trend to the requested months while keeping the distribution on all deduplicated accounts', async () => {
    const version = 'd3-hollenbeck-test000000';
    const item = (id: number, user: string, flagged: boolean, reviewDate: string | null) => ({
      result_id: id, task_id: `t${id}`, user_key: user, product_id: 'P', text_excerpt: '占位', authenticity: flagged ? 'fake' : 'real', confidence: 0.9,
      semantic_type: 'uncertain', behavior_type: 'insufficient_evidence', risk_source: 'uncertain', action: flagged ? 'review' : 'keep', model_version: version,
      review_date: reviewDate, data_source: 'real_model', is_mock: false, is_proxy_task: false, created_at: '2026-12-05T04:00:00Z',
    });
    const items = [
      item(1, 'a', true, '2020-05-01'), item(2, 'a', true, '2020-05-04'), item(3, 'b', false, '2020-05-01'),
      item(4, 'c', false, '2020-05-03'), item(5, 'd', false, null),
      item(6, 'e', true, '2013-03-08'), item(7, 'f', false, '2026-12-05'),
    ];
    const paginatedItems = [
      ...items.slice(0, 6),
      ...Array.from({ length: 94 }, (_, index) => item(index + 8, 'd', false, null)),
      { ...items[6], authenticity: 'fake', action: 'block', semantic_type: 'advertising', behavior_type: 'bot_like' },
    ];
    const requestedPages: number[] = [];
    server.use(
      http.get('/api/v1/models', () => HttpResponse.json([{ version, model_name: 't', tokenizer_name: 't', config: {}, metrics: null, checkpoint_sha256: 'x', is_active: true, created_at: '2026-12-05T00:00:00Z' }])),
      http.get('/api/v1/results/:id', () => HttpResponse.json({ ...items[0], review_id: null, explanation: null })),
      http.get('/api/v1/results', ({ request }) => {
        const { searchParams } = new URL(request.url);
        const page = Number(searchParams.get('page'));
        const size = Number(searchParams.get('page_size'));
        requestedPages.push(page);
        return HttpResponse.json({ items: paginatedItems.slice((page - 1) * size, page * size), total: paginatedItems.length, page, page_size: size });
      }),
    );
    const wrapper = await mountOverview();
    const text = wrapper.text();
    expect(requestedPages).toEqual([1, 2]);
    expect(wrapper.findAll('.stats strong').map((node) => node.text())).toEqual(['101', '4', '3', '100']);
    expect(wrapper.findAll('.row-dist .app-card').map((card) => card.findAll('.score-row .value').map((node) => node.text()))).toEqual([
      ['97 条', '3 条', '1 条'],
      ['0 条', '0 条', '0 条', '1 条'],
      ['0 条', '0 条', '0 条', '1 条', '100 条'],
    ]);
    expect(text).toContain('账号检测趋势');
    expect(text).toContain('按月统计评论日期 · 2016-01 ～ 2025-12 · 区间内 3 个账号');
    const months = wrapper.findAll('svg.trend g title').map((node) => node.text());
    expect(months).toHaveLength(120);
    expect(months[0]).toBe('2016-01：低于阈值 0 个账号，超过阈值 0 个账号');
    expect(months.at(-1)).toBe('2025-12：低于阈值 0 个账号，超过阈值 0 个账号');
    expect(months.filter((month) => !month.endsWith('低于阈值 0 个账号，超过阈值 0 个账号'))).toEqual([
      '2020-05：低于阈值 2 个账号，超过阈值 1 个账号',
    ]);
    expect(text).toContain('账号风险分布');
    expect(text).toContain('超过阈值3 个账号');
    expect(text).toContain('低于阈值3 个账号');
    expect(text).not.toContain('真实性分布');
    await wrapper.get('button.refresh').trigger('click');
    await flushPromises();
    expect(requestedPages).toEqual([1, 2, 1, 2]);
    expect(wrapper.text()).toContain('低于阈值3 个账号');
  });

  it('shows a retryable error when the service is unavailable', async () => {
    server.use(http.get('/api/v1/health', () => HttpResponse.json({ detail: '服务暂不可用' }, { status: 503 })));
    const wrapper = await mountOverview();
    expect(wrapper.text()).toContain('服务暂不可用');
    expect(wrapper.text()).toContain('检测服务不可用');
    expect(wrapper.text()).toContain('重新加载');
  });

  it('does not show page-one totals or distributions if a later page fails', async () => {
    server.use(http.get('/api/v1/results', ({ request }) => {
      const page = Number(new URL(request.url).searchParams.get('page'));
      if (page === 1) return HttpResponse.json({ items: [], total: 101, page, page_size: 100 });
      return HttpResponse.json({ detail: '后续记录加载失败' }, { status: 503 });
    }));
    const wrapper = await mountOverview();
    expect(wrapper.get('.alert-bar').text()).toContain('后续记录加载失败');
    expect(wrapper.findAll('.stats strong').map((node) => node.text())).toEqual(['—', '—', '—', '—']);
    expect(wrapper.find('.row-dist').exists()).toBe(false);
  });
});
