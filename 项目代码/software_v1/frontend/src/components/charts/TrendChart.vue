<script setup lang="ts">
// 堆叠柱状图：每根柱子下段为 real、上段为 fake，柱顶显示该桶总数。
// 高度固定，宽度跟随容器（ResizeObserver），这样宽屏下文字和柱子不会被等比放大。
// 桶很多（如按月跨十年）时进入密集模式：柱子加宽占满、隔几根标一个横轴标签、不画柱顶数字，数值看悬停提示。
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';

const props = withDefaults(defineProps<{
  days: { key: string; label: string; fake: number; real: number }[];
  labels?: { real: string; fake: string; unit: string };
  fakeTone?: 'fake' | 'warn';
}>(), { labels: () => ({ real: '真实', fake: '疑似虚假', unit: '条' }), fakeTone: 'fake' });

const H = 260, LEFT = 36, RIGHT = 8, TOP = 20, BOTTOM = 30;
const root = ref<HTMLElement | null>(null);
const W = ref(640);
const plotW = computed(() => W.value - LEFT - RIGHT);
const plotH = H - TOP - BOTTOM;
let observer: ResizeObserver | undefined;
onMounted(() => {
  if (!root.value || typeof ResizeObserver === 'undefined') return;
  observer = new ResizeObserver(([entry]) => { if (entry.contentRect.width > 0) W.value = Math.round(entry.contentRect.width); });
  observer.observe(root.value);
});
onBeforeUnmount(() => observer?.disconnect());
// 纵轴上限取"好看"的整数，分 4 格
const yMax = computed(() => {
  const max = Math.max(4, ...props.days.map((d) => d.fake + d.real));
  const step = Math.ceil(max / 4 / (max > 40 ? 10 : max > 20 ? 5 : 1)) * (max > 40 ? 10 : max > 20 ? 5 : 1);
  return step * 4;
});
const ticks = computed(() => [0, 1, 2, 3, 4].map((i) => ({ value: (yMax.value / 4) * i, y: TOP + plotH - (plotH / 4) * i })));
// 每根柱子分到的宽度小于 28px 就算密集
const dense = computed(() => plotW.value / Math.max(props.days.length, 1) < 28);
const labelEvery = computed(() => {
  const spacing = props.days.some((day) => day.label.length > 5) ? 64 : 42;
  return Math.max(1, Math.ceil(spacing * props.days.length / plotW.value));
});
const bars = computed(() => {
  const band = plotW.value / Math.max(props.days.length, 1);
  const width = dense.value ? Math.max(1.5, band * 0.78) : Math.min(36, band * 0.4);
  const scale = (n: number) => (n / yMax.value) * plotH;
  return props.days.map((d, i) => {
    const x = LEFT + band * i + (band - width) / 2;
    const realH = scale(d.real), fakeH = scale(d.fake);
    const base = TOP + plotH;
    const last = props.days.length - 1;
    const showLabel = i === last || (i % labelEvery.value === 0 && (i === 0 || last - i > labelEvery.value));
    return { key: d.key, label: d.label, showLabel, anchor: i === last && labelEvery.value > 1 ? 'end' : 'middle', realCount: d.real, fakeCount: d.fake, x, width, cx: x + width / 2, real: { y: base - realH, h: realH }, fake: { y: base - realH - fakeH, h: fakeH }, total: d.fake + d.real, topY: base - realH - fakeH };
  });
});
</script>

<template>
  <div ref="root" class="trend-wrap">
  <svg class="trend" :width="W" :height="H" :viewBox="`0 0 ${W} ${H}`" role="img" aria-label="按时间统计的检测数量">
    <g v-for="t in ticks" :key="t.value">
      <line class="grid" :class="{ base: t.value === 0 }" :x1="LEFT" :x2="W - RIGHT" :y1="t.y" :y2="t.y" />
      <text class="axis" :x="LEFT - 8" :y="t.y + 4" text-anchor="end">{{ t.value }}</text>
    </g>
    <g v-for="b in bars" :key="b.key">
      <title>{{ b.label }}：{{ labels.real }} {{ b.realCount }} {{ labels.unit }}，{{ labels.fake }} {{ b.fakeCount }} {{ labels.unit }}</title>
      <rect v-if="b.real.h > 0" class="real" :x="b.x" :y="b.real.y" :width="b.width" :height="b.real.h" />
      <rect v-if="b.fake.h > 0" class="fake" :class="fakeTone" :x="b.x" :y="b.fake.y" :width="b.width" :height="b.fake.h" />
      <text v-if="b.total && !dense" class="total" :x="b.cx" :y="b.topY - 6" text-anchor="middle">{{ b.total }}</text>
      <text v-if="b.showLabel" class="axis" :x="b.cx" :y="H - 8" :text-anchor="b.anchor">{{ b.label }}</text>
    </g>
  </svg>
  </div>
</template>

<style scoped>
.trend-wrap { width: 100%; min-width: 0; }
.trend { display: block; }
.grid { stroke: var(--color-line); stroke-dasharray: 3 3; }
.grid.base { stroke: var(--color-line-strong); stroke-dasharray: none; }
.axis { fill: var(--color-text-muted); font-size: 12px; font-variant-numeric: tabular-nums; }
.real { fill: var(--color-primary); }
.fake { fill: var(--color-fake); }
.fake.warn { fill: var(--color-warn); }
.total { fill: var(--color-text-secondary); font-size: 12px; font-weight: 600; font-variant-numeric: tabular-nums; }
</style>
