import { afterEach, describe, it, expect } from 'vitest';
import {
  fmtPercent,
  fmtBytes,
  fmtRate,
  fmtMs,
  fmtDuration,
  fmtClock,
  formatTimestamp,
  formatTime,
  configureDateDisplay,
  EM_DASH,
} from './format';

describe('fmtPercent', () => {
  it('should format a percentage with one decimal', () => {
    expect(fmtPercent(0.5)).toBe('0.5%');
    expect(fmtPercent(0.123)).toBe('0.1%');
    expect(fmtPercent(1)).toBe('1.0%');
  });

  it('should handle null/undefined', () => {
    expect(fmtPercent(null)).toBe(EM_DASH);
    expect(fmtPercent(undefined)).toBe(EM_DASH);
    // NaN is not null or undefined, so it formats as NaN%
    expect(fmtPercent(NaN)).toBe('NaN%');
  });

  it('should handle edge cases', () => {
    expect(fmtPercent(0)).toBe('0.0%');
    expect(fmtPercent(-0.1)).toBe('-0.1%');
  });
});

describe('fmtBytes', () => {
  it('should format bytes in IEC units', () => {
    expect(fmtBytes(0)).toBe('0.0 B');
    expect(fmtBytes(1024)).toBe('1.0 KB');
    expect(fmtBytes(1024 * 1024)).toBe('1.0 MB');
    expect(fmtBytes(1024 * 1024 * 1024)).toBe('1.0 GB');
    expect(fmtBytes(1024 * 1024 * 1024 * 1024)).toBe('1.0 TB');
  });

  it('should handle small values', () => {
    expect(fmtBytes(500)).toBe('500.0 B');
    expect(fmtBytes(1)).toBe('1.0 B');
  });

  it('should handle large values with decimals', () => {
    expect(fmtBytes(1536)).toBe('1.5 KB');
  });
});

describe('fmtRate', () => {
  it('should format bytes per second', () => {
    expect(fmtRate(100)).toBe('100.0 B/s');
    expect(fmtRate(1024)).toBe('1.0 KB/s');
    expect(fmtRate(1024 * 1024)).toBe('1.0 MB/s');
  });

  it('should handle zero', () => {
    expect(fmtRate(0)).toBe('0.0 B/s');
  });
});

describe('fmtMs', () => {
  it('should format milliseconds', () => {
    expect(fmtMs(0)).toBe('0ms');
    expect(fmtMs(1)).toBe('1ms');
    expect(fmtMs(999)).toBe('999ms');
    expect(fmtMs(1000)).toBe('1.0s');
    expect(fmtMs(1500)).toBe('1.5s');
  });
});

describe('fmtDuration', () => {
  it('should format duration in human-readable form', () => {
    expect(fmtDuration(0)).toBe('0ms');
    expect(fmtDuration(1000)).toBe('1.0s');
    expect(fmtDuration(3000)).toBe('3.0s');
    expect(fmtDuration(60000)).toBe('1m 0s');
    expect(fmtDuration(120000)).toBe('2m 0s');
    expect(fmtDuration(3600000)).toBe('60m 0s');
  });
});

describe('fmtClock', () => {
  it('should format clock time HH:MM:SS', () => {
    expect(fmtClock(0)).toBe('00:00:00');
    expect(fmtClock(3600000)).toBe('01:00:00');
    expect(fmtClock(3661000)).toBe('01:01:01');
    expect(fmtClock(90061000)).toBe('25:01:01');
  });
});

describe('formatTimestamp', () => {
  afterEach(() => configureDateDisplay('Asia/Kolkata', 'locale'));

  it('should format a timestamp to date string', () => {
    const date = new Date('2024-01-15T10:30:00Z');
    const result = formatTimestamp(date.getTime());
    expect(typeof result).toBe('string');
    expect(result).toContain('2024');
    expect(result).toContain('Jan');
    expect(result).toContain('15');
  });

  it('should handle null/undefined', () => {
    expect(formatTimestamp(null)).toBe(EM_DASH);
    expect(formatTimestamp(undefined)).toBe(EM_DASH);
  });

  it('uses the configured timezone and date format', () => {
    configureDateDisplay('America/Los_Angeles', 'YYYY-MM-DD HH:mm:ss');
    expect(formatTimestamp(Date.parse('2024-01-01T00:00:00Z'))).toBe('2023-12-31 16:00:00');
  });

  it('formats timestamps in IST by default', () => {
    configureDateDisplay('', 'YYYY-MM-DD HH:mm:ss');
    const timestamp = Date.parse('2024-01-01T00:00:00Z');
    expect(formatTimestamp(timestamp)).toBe('2024-01-01 05:30:00');
    expect(formatTime(timestamp, { hour12: false, hour: '2-digit', minute: '2-digit' })).toBe('05:30');
  });
});

describe('EM_DASH', () => {
  it('should be the em dash character', () => {
    expect(EM_DASH).toBe('\u2014');
  });
});