export type BucketUnit = 'day' | 'month' | 'year';
export interface CalendarBucket { key: string; label: string; flagged: number; below: number }
export interface CalendarBuckets {
  unit: BucketUnit;
  buckets: CalendarBucket[];
  range: readonly [string, string] | null;
  undated: number;
}

const DAY_MS = 86_400_000;
const MAX_DAY_SPAN = 60;
const MAX_MONTH_SPAN = 200;

export function reviewDay(value?: string | null): string | null {
  const day = /^(\d{4}-\d{2}-\d{2})(?:$|T)/.exec(value ?? '')?.[1];
  if (!day) return null;
  const date = new Date(`${day}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().startsWith(day) ? day : null;
}

export function unitLabel(unit: BucketUnit): string {
  return unit === 'day' ? '按天' : unit === 'month' ? '按月' : '按年';
}

export function bucketByCalendar(
  items: Iterable<{ date?: string | null; flagged: boolean }>,
  monthRange?: readonly [string, string],
): CalendarBuckets {
  const counts = new Map<string, { flagged: number; below: number }>();
  let min = '', max = '';
  let undated = 0;
  for (const item of items) {
    const day = reviewDay(item.date);
    if (!day) {
      undated += 1;
      continue;
    }
    if (monthRange && (day < monthRange[0] || day > monthRange[1])) continue;
    if (!min || day < min) min = day;
    if (day > max) max = day;
    const count = counts.get(day) ?? { flagged: 0, below: 0 };
    count[item.flagged ? 'flagged' : 'below'] += 1;
    counts.set(day, count);
  }
  const range = monthRange ?? (min ? [min, max] as const : null);
  if (!range) return { unit: 'day', buckets: [], range: null, undated };

  const first = new Date(`${range[0]}T00:00:00Z`), last = new Date(`${range[1]}T00:00:00Z`);
  const monthSpan = (last.getUTCFullYear() - first.getUTCFullYear()) * 12 + last.getUTCMonth() - first.getUTCMonth() + 1;
  const daySpan = (last.getTime() - first.getTime()) / DAY_MS + 1;
  const unit: BucketUnit = monthRange ? 'month' : daySpan <= MAX_DAY_SPAN ? 'day' : monthSpan <= MAX_MONTH_SPAN ? 'month' : 'year';
  const keyLength = unit === 'day' ? 10 : unit === 'month' ? 7 : 4;

  const index = new Map<string, CalendarBucket>();
  const cursor = new Date(first);
  const end = last.getTime();
  if (unit === 'month') cursor.setUTCDate(1);
  if (unit === 'year') cursor.setUTCMonth(0, 1);
  while (cursor.getTime() <= end) {
    const key = cursor.toISOString().slice(0, keyLength);
    index.set(key, { key, label: unit === 'day' ? key.slice(5) : key, flagged: 0, below: 0 });
    if (unit === 'day') cursor.setUTCDate(cursor.getUTCDate() + 1);
    else if (unit === 'month') cursor.setUTCMonth(cursor.getUTCMonth() + 1);
    else cursor.setUTCFullYear(cursor.getUTCFullYear() + 1);
  }
  for (const [day, count] of counts) {
    const bucket = index.get(day.slice(0, keyLength))!;
    bucket.flagged += count.flagged;
    bucket.below += count.below;
  }
  return { unit, buckets: [...index.values()], range, undated };
}
