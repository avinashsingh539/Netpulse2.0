// Number and date formatting helpers for NetPulse 2.0.
// All timestamps are UTC epoch milliseconds.
// Centralized formatting — UI components must not call toFixed() or format numbers directly.

export const EM_DASH = '\u2014';
export const DEFAULT_DISPLAY_TIMEZONE = 'Asia/Kolkata';

let displayTimezone = DEFAULT_DISPLAY_TIMEZONE;
let displayDateFormat = 'locale';

export function configureDateDisplay(timezone: string, dateFormat: string) {
  displayTimezone = timezone || DEFAULT_DISPLAY_TIMEZONE;
  displayDateFormat = dateFormat || 'locale';
}

export function formatTimestamp(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return EM_DASH;
  const date = new Date(ms);
  const options: Intl.DateTimeFormatOptions = {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  };
  if (displayTimezone !== 'local') options.timeZone = displayTimezone;
  if (displayDateFormat === 'locale') return date.toLocaleString(undefined, options);

  const parts = new Intl.DateTimeFormat('en-US', {
    ...options,
    month: '2-digit',
    day: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(date);
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  const year = values.year;
  const month = values.month;
  const day = values.day;
  const time = `${values.hour}:${values.minute}:${values.second}`;
  if (displayDateFormat === 'MM/DD/YYYY HH:mm:ss') return `${month}/${day}/${year} ${time}`;
  if (displayDateFormat === 'DD/MM/YYYY HH:mm:ss') return `${day}/${month}/${year} ${time}`;
  return `${year}-${month}-${day} ${time}`;
}

export function formatTime(
  ms: number | null | undefined,
  timeOptions?: Intl.DateTimeFormatOptions,
): string {
  if (ms === null || ms === undefined) return EM_DASH;
  const options: Intl.DateTimeFormatOptions = {
    hour: '2-digit',
    minute: '2-digit',
    ...(timeOptions === undefined ? { second: '2-digit' } : {}),
    ...timeOptions,
  };
  if (displayTimezone !== 'local') options.timeZone = displayTimezone;
  return new Date(ms).toLocaleTimeString(undefined, options);
}

// Format a UTC epoch millisecond timestamp as a relative time (e.g. "2m ago")
export function formatRelativeTime(ms: number): string {
  const now = Date.now();
  const diff = now - ms;
  const absDiff = Math.abs(diff);

  const seconds = Math.floor(absDiff / 1000);
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const days = Math.floor(hours / 24);

  if (seconds < 60) {
    return `${seconds}s ago`;
  }
  if (minutes < 60) {
    return `${minutes}m ago`;
  }
  if (hours < 24) {
    return `${hours}h ago`;
  }
  return `${days}d ago`;
}

// Format a clock time (HH:MM:SS)
export function fmtClock(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return EM_DASH;
  const totalSeconds = Math.floor(ms / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  return `${hours.toString().padStart(2, '0')}:${minutes.toString().padStart(2, '0')}:${seconds.toString().padStart(2, '0')}`;
}

// Format a relative time string
export function fmtRelative(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return EM_DASH;
  return formatRelativeTime(ms);
}

// Format a percentage value with one decimal
export function fmtPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return EM_DASH;
  return `${value.toFixed(1)}%`;
}

// Format bytes with IEC units
export function fmtBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return EM_DASH;
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let size = bytes;
  let unitIndex = 0;
  while (size >= 1024 && unitIndex < units.length - 1) {
    size /= 1024;
    unitIndex++;
  }
  return `${size.toFixed(1)} ${units[unitIndex]}`;
}

// Format a rate (bytes per second)
export function fmtRate(bps: number | null | undefined): string {
  if (bps === null || bps === undefined) return EM_DASH;
  const units = ['B/s', 'KB/s', 'MB/s', 'GB/s'];
  let size = bps;
  let unitIndex = 0;
  while (size >= 1024 && unitIndex < units.length - 1) {
    size /= 1024;
    unitIndex++;
  }
  return `${size.toFixed(1)} ${units[unitIndex]}`;
}

// Format milliseconds
export function fmtMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return EM_DASH;
  if (ms < 1000) return `${ms.toFixed(0)}ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  const minutes = Math.floor(seconds / 60);
  const remainingSeconds = seconds % 60;
  return `${minutes}m ${remainingSeconds.toFixed(0)}s`;
}

// Format a duration in milliseconds (alias for fmtMs for clarity)
export function fmtDuration(ms: number | null | undefined): string {
  return fmtMs(ms);
}

// Format a number with fixed decimal places
export function formatNumber(value: number, decimals: number = 2): string {
  return value.toFixed(decimals);
}

// Format a percentage value (alias for fmtPercent)
export function formatPercentage(value: number): string {
  return fmtPercent(value);
}

// Format a duration in milliseconds (alias)
export function formatDuration(ms: number): string {
  return fmtMs(ms);
}

// Truncate a string with ellipsis
export function truncate(str: string, maxLength: number): string {
  if (str.length <= maxLength) return str;
  return str.slice(0, maxLength - 3) + '...';
}