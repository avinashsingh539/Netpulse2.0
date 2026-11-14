import type { HostStatus } from './types';
import type { FleetHealth } from './status';
import {
  deriveHostStatus,
  STALE_THRESHOLD_MS,
  HEALTH_OK_MIN,
  HEALTH_WARN_MIN,
} from './status';

export function healthScore(host: {
  last_seen: number | null;
  cpu?: number | null;
  mem?: number | null;
  latency?: number | null;
  loss?: number | null;
  status?: HostStatus;
}): number | null {
  const now = Date.now();
  let score = 0;
  let weightSum = 0;

  if (host.last_seen !== null && host.last_seen !== undefined) {
    const age = now - host.last_seen;
    const connectivityScore = age < STALE_THRESHOLD_MS
      ? Math.max(0, 100 - (age / STALE_THRESHOLD_MS) * 100)
      : 0;
    score += connectivityScore * 0.4;
    weightSum += 0.4;
  }

  if (host.cpu !== null && host.cpu !== undefined) {
    const cpuScore = Math.max(0, 100 - host.cpu);
    score += cpuScore * 0.2;
    weightSum += 0.2;
  }

  if (host.mem !== null && host.mem !== undefined) {
    const memScore = Math.max(0, 100 - host.mem);
    score += memScore * 0.2;
    weightSum += 0.2;
  }

  let probeScore = 100;
  if (host.latency !== null && host.latency !== undefined) {
    probeScore = Math.max(0, Math.min(100, 100 - ((host.latency - 50) / 100) * 100));
  }
  if (host.loss !== null && host.loss !== undefined) {
    const lossScore = Math.max(0, 100 - (host.loss / 10) * 100);
    probeScore = Math.min(probeScore, lossScore);
  }
  score += probeScore * 0.2;
  weightSum += 0.2;

  if (weightSum === 0) return null;
  return Math.round(score / weightSum);
}

export function healthScoreColor(score: number): string {
  if (score >= HEALTH_OK_MIN) return '#2FBF71';
  if (score >= HEALTH_WARN_MIN) return '#F5A524';
  return '#F0524F';
}

export function deriveFleetHealth(hosts: Array<{
  last_seen: number | null;
  cpu?: number | null;
  mem?: number | null;
  latency?: number | null;
  loss?: number | null;
  status?: HostStatus;
}>): FleetHealth {
  const total = hosts.length;
  let online = 0;
  let stale = 0;
  let offline = 0;
  let unknown = 0;
  let scoreSum = 0;
  let scoreCount = 0;
  let cpuSum = 0;
  let cpuCount = 0;
  let memSum = 0;
  let memCount = 0;
  let latencySum = 0;
  let latencyCount = 0;

  for (const h of hosts) {
    const status = deriveHostStatus(h);
    if (status === 'online') online++;
    else if (status === 'stale') stale++;
    else if (status === 'offline') offline++;
    else unknown++;

    const s = healthScore(h);
    if (s !== null) {
      scoreSum += s;
      scoreCount++;
    }

    if (h.cpu !== null && h.cpu !== undefined) {
      cpuSum += h.cpu;
      cpuCount++;
    }
    if (h.mem !== null && h.mem !== undefined) {
      memSum += h.mem;
      memCount++;
    }
    if (h.latency !== null && h.latency !== undefined) {
      latencySum += h.latency;
      latencyCount++;
    }
  }

  return {
    total,
    online,
    stale,
    offline,
    unknown,
    healthScore: scoreCount > 0 ? Math.round(scoreSum / scoreCount) : null,
    avgCpu: cpuCount > 0 ? cpuSum / cpuCount : null,
    avgMem: memCount > 0 ? memSum / memCount : null,
    avgLatency: latencyCount > 0 ? latencySum / latencyCount : null,
  };
}

export interface SubnetHealth extends FleetHealth {
  subnetId: string;
  subnetName: string;
  cidr: string;
}
export function deriveSubnetHealth(allHosts: any[], subnet: { id: string; name: string; cidr: string }): SubnetHealth {
  const subnetHosts = allHosts.filter((h) => h.subnet_id === subnet.id);
  const statuses = subnetHosts.map((h) => deriveHostStatus(h));
  const online = statuses.filter((s) => s === 'online').length;
  const stale = statuses.filter((s) => s === 'stale').length;
  const offline = statuses.filter((s) => s === 'offline').length;
  const total = subnetHosts.length;

  const health = deriveFleetHealth(subnetHosts);
  return {
    subnetId: subnet.id,
    subnetName: subnet.name,
    cidr: subnet.cidr,
    total,
    online,
    stale,
    offline,
    unknown: total - online - stale - offline,
    healthScore: health.healthScore,
    avgCpu: health.avgCpu,
    avgMem: health.avgMem,
    avgLatency: health.avgLatency,
  };
}

