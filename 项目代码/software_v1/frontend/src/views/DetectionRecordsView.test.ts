import { flushPromises, mount } from '@vue/test-utils';
import { HttpResponse, http } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from '../mocks/server';
import DetectionRecordsView from './DetectionRecordsView.vue';

async function settle() {
  await new Promise((resolve) => setTimeout(resolve, 25));
  await flushPromises();
}

describe('DetectionRecordsView', () => {
  it('loads the first page and enables pagination', async () => {
    const wrapper = mount(DetectionRecordsView);
    await settle();
    expect(wrapper.findAll('.record-table tbody tr')).toHaveLength(10);
    expect(wrapper.text()).toContain('共 26 条');
    expect(wrapper.findAll('.page-btn').map((button) => button.text())).toEqual(['1', '2', '3']);
    expect(wrapper.get('.page-btn.on').text()).toBe('1');
    await wrapper.get('button[aria-label="下一页"]').trigger('click');
    await settle();
    expect(wrapper.get('.page-btn.on').text()).toBe('2');
    expect(wrapper.text()).toContain('显示 11–20');
  });

  it('links each record to its result detail', async () => {
    const wrapper = mount(DetectionRecordsView, {
      global: { stubs: { RouterLink: { props: ['to'], template: '<a :href="to"><slot /></a>' } } },
    });
    await settle();
    expect(wrapper.get('a[href="/results/3001"]').attributes('href')).toBe('/results/3001');
  });

  it('filters by authenticity and action', async () => {
    const wrapper = mount(DetectionRecordsView);
    await settle();
    await wrapper.get('.action-select').setValue('block');
    await wrapper.findAll('.auth-tabs button').find((button) => button.text().startsWith('疑似虚假'))!.trigger('click');
    await settle();
    expect(wrapper.get('.auth-tabs .on').text()).toMatch(/^疑似虚假\d+$/);
    const labels = wrapper.findAll('.auth-tag');
    expect(labels.length).toBeGreaterThan(0);
    expect(labels.every((item) => item.text() === '疑似虚假')).toBe(true);
    expect(wrapper.findAll('.action-tag').every((item) => item.text() === '拦截')).toBe(true);
  });

  it('searches review content and shows an empty state', async () => {
    const wrapper = mount(DetectionRecordsView);
    await settle();
    await wrapper.get('.keyword-field input').setValue('不存在的记录');
    await wrapper.get('button[type="submit"]').trigger('submit');
    await settle();
    expect(wrapper.text()).toContain('未找到检测记录');
    expect(wrapper.text()).toContain('共 0 条');
  });

  it('resets all filters', async () => {
    const wrapper = mount(DetectionRecordsView);
    await settle();
    await wrapper.get('.keyword-field input').setValue('REV-202608-001');
    await wrapper.get('button[type="submit"]').trigger('submit');
    await settle();
    expect(wrapper.text()).toContain('共 1 条');
    await wrapper.get('.reset-filters').trigger('click');
    await settle();
    expect(wrapper.text()).toContain('共 26 条');
  });

  it('shows and retries a network error', async () => {
    server.use(http.get('/api/v1/results', () => HttpResponse.error()));
    const wrapper = mount(DetectionRecordsView);
    await settle();
    expect(wrapper.text()).toContain('无法连接检测服务');
    expect(wrapper.text()).toContain('重新加载');
  });
});

it('shows D3 account counts, model risk and the saved review in the queue', async () => {
  server.use(http.get('/api/v1/review/accounts', ({ request }) => {
    const status = new URL(request.url).searchParams.get('review_status');
    return HttpResponse.json({
      total: status === 'pending' ? 0 : 1,
      candidate_accounts: 1,
      candidate_records: 2,
      items: status === 'pending' ? [] : [{
        user_key: '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
        result_id: 4321, score: 0.9, risk_level: 'medium', record_count: 2,
        created_at: '2026-12-05T00:00:00',
        decision: { decision: 'approved', action: 'keep', note: 'checked', reviewer_id: 1, reviewed_at: '2026-12-05T00:00:00' },
      }],
    });
  }));
  const wrapper = mount(DetectionRecordsView, {
    props: { mode: 'review' },
    global: { stubs: { RouterLink: { props: ['to'], template: '<a :href="to"><slot /></a>' } } },
  });
  await settle();
  expect(wrapper.get('.head-stats').text()).toContain('入队账号数1个');
  expect(wrapper.get('.head-stats').text()).toContain('入队检测记录数2条');
  const row = wrapper.get('.account-table tbody tr');
  expect(row.findAll('td').map((cell) => cell.text()).slice(1, 5)).toEqual(['2 条', '90.0%', '中', '通过保留']);
  expect(row.get('a').attributes('href')).toBe('/results/4321?from=review');
  await wrapper.get('.action-select').setValue('pending');
  await wrapper.get('form').trigger('submit');
  await settle();
  expect(wrapper.get('.table-foot').text()).toContain('共 0 个账号');
  expect(wrapper.get('.head-stats').text()).toContain('入队账号数1个');
});
