// Host status definitions and helpers for NetPulse 2.0.
// Single authoritative source: backend determines host status.
// Frontend must not independently invent status definitions.

import type { HostStatus } from './types';

// Status display configuration
export const STATUS_CONFIG: Record<HostStatus, { label: string; color: string; badge: string }> = {
  online: { label: 'Online', color: 'text-green-400', badge: 'bg-green-500/20 text-green-400' },
  stale: { label: 'Stale', color: 'text-amber-400', badge: 'bg-amber-500/20 text-amber-400' },
  offline: { label: 'Offline', color: 'text-red-400', badge: 'bg-red-500/20 text-red-400' },
  unknown: { label: 'Unknown', color: 'text-slate-400', badge: 'bg-slate-500/20 text-slate-400' },
};

// Heartbeat thresholds (milliseconds)
export const STALE_THRESHOLD_MS = 45 * 1000; // 45 seconds
export const OFFLINE_THRESHOLD_MS = 5 * 60 * 1000; // 5 minutes

// Health score band thresholds
export const HEALTH_OK_MIN = 85;
export const HEALTH_WARN_MIN = 60;

// Get display config for a host status
export function getStatusConfig(status: HostStatus) {
  return STATUS_CONFIG[status];
}

// Determine if a host is considered "healthy" (online)
export function isHostOnline(status: HostStatus): boolean {
  return status === 'online';
}

// Determine if a host needs attention (stale or offline)
export function needsAttention(status: HostStatus): boolean {
  return status === 'stale' || status === 'offline';
}

// Stale means no recent report was received; it does NOT prove the computer is powered off.
export const STALE_EXPLANATION =
  'No recent report received. This does not prove the computer is powered off or disconnected.';

// Offline means the host has been explicitly marked as unreachable.
export const OFFLINE_EXPLANATION =
  'Host is offline. Connectivity has been confirmed lost.';

export interface FleetHealth {
  total: number;
  online: number;
  stale: number;
  offline: number;
  unknown: number;
  healthScore: number | null;
  avgCpu: number | null;
  avgMem: number | null;
  avgLatency: number | null;
}

// Determine host status based on last_seen timestamp
export function deriveHostStatus(host: {
  last_seen: number | null;
  status?: HostStatus;
}): HostStatus {
  const now = Date.now();

  if (host.last_seen === null || host.last_seen === undefined) {
    return 'unknown';
  }

  const age = now - host.last_seen;

  if (age < STALE_THRESHOLD_MS) {
    return host.status || 'online';
  } else if (age < OFFLINE_THRESHOLD_MS) {
    return 'stale';
  } else {
    return 'offline';
  }
}