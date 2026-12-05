import { describe, expect, it } from 'vitest';
import { bucketByCalendar } from './calendar-buckets';

describe('bucketByCalendar', () => {
  it('uses days for a short real span and fills the days in between with zero', () => {
    const result = bucketByCalendar([
      { date: '2020-05-01', flagged: true }, { date: '2020-05-01', flagged: false }, { date: '2020-05-04', flagged: false },
    ]);
    expect(result.unit).toBe('day');
    expect(result.buckets.map((b) => [b.key, b.flagged, b.below])).toEqual([
      ['2020-05-01', 1, 1], ['2020-05-02', 0, 0], ['2020-05-03', 0, 0], ['2020-05-04', 0, 1],
    ]);
  });

  it('uses calendar months for a long span and keeps every month between the first and last date', () => {
    const result = bucketByCalendar([
      { date: '2013-03-08', flagged: false }, { date: '2013-03-30T00:00:00Z', flagged: true }, { date: '2013-06-02', flagged: false },
    ]);
    expect(result.unit).toBe('month');
    expect(result.range).toEqual(['2013-03-08', '2013-06-02']);
    expect(result.buckets.map((b) => b.key)).toEqual(['2013-03', '2013-04', '2013-05', '2013-06']);
    expect(result.buckets[0]).toMatchObject({ flagged: 1, below: 1 });
  });

  it('falls back to years when the span is more than 200 months, and counts undated items separately', () => {
    const result = bucketByCalendar([
      { date: '2000-01-15', flagged: false }, { date: '2026-12-05', flagged: true }, { date: null, flagged: true }, { date: 'bad', flagged: false },
    ]);
    expect(result.unit).toBe('year');
    expect(result.buckets).toHaveLength(27);
    expect(result.undated).toBe(2);
    expect(result.buckets.reduce((sum, b) => sum + b.flagged + b.below, 0)).toBe(2);
  });

  it('returns no buckets when nothing has a date', () => {
    expect(bucketByCalendar([{ date: null, flagged: true }, { date: '2026-02-30', flagged: false }])).toEqual({
      unit: 'day', buckets: [], range: null, undated: 2,
    });
  });
});
