// Mock simulator for NetPulse 2.0.
// Generates realistic simulated monitoring data for development and testing.
// All data flows through this single source - components never generate their own metrics.

import type {
  Host,
  HostStatus,
  MetricId,
  MetricUnit,
  Subnet,
} from '../types';
import {
  METRIC_IDS,
  METRIC_UNITS,
} from '../types';

const now = Date.now();

// ---------------------------------------------------------------------------
// Subnet definitions
// ---------------------------------------------------------------------------

export const SUBNETS: Subnet[] = [
  {
    id: 'subnet-01',
    name: 'Engineering Lab',
    cidr: '192.168.10.0/24',
    description: 'Development and engineering workstations',
    discovery_source: 'manual',
    gateway: null,
    discovered_at: null,
    last_discovered_at: null,
    created_at: now - 86400000,
    updated_at: now,
  },
  {
    id: 'subnet-02',
    name: 'Computer Lab',
    cidr: '192.168.20.0/24',
    description: 'General purpose computer lab',
    discovery_source: 'manual',
    gateway: null,
    discovered_at: null,
    last_discovered_at: null,
    created_at: now - 86400000,
    updated_at: now,
  },
  {
    id: 'subnet-03',
    name: 'Administration',
    cidr: '192.168.30.0/24',
    description: 'Administrative workstations',
    discovery_source: 'manual',
    gateway: null,
    discovered_at: null,
    last_discovered_at: null,
    created_at: now - 86400000,
    updated_at: now,
  },
];

// ---------------------------------------------------------------------------
// Host definitions (24 hosts, 8 per subnet)
// ---------------------------------------------------------------------------

const HOST_TEMPLATES = [
  { hostname: 'LAB-PC-01', subnetId: 'subnet-01', ipBase: '192.168.10.10', os: 'Windows 11', baseCpu: 12, baseMem: 45 },
  { hostname: 'LAB-PC-02', subnetId: 'subnet-01', ipBase: '192.168.10.11', os: 'Windows 10', baseCpu: 8, baseMem: 38 },
  { hostname: 'LAB-PC-03', subnetId: 'subnet-01', ipBase: '192.168.10.12', os: 'Ubuntu 22.04', baseCpu: 15, baseMem: 52 },
  { hostname: 'LAB-PC-04', subnetId: 'subnet-01', ipBase: '192.168.10.13', os: 'Windows 11', baseCpu: 6, baseMem: 30 },
  { hostname: 'LAB-PC-05', subnetId: 'subnet-01', ipBase: '192.168.10.14', os: 'Ubuntu 20.04', baseCpu: 22, baseMem: 68 },
  { hostname: 'LAB-PC-06', subnetId: 'subnet-01', ipBase: '192.168.10.15', os: 'Windows 10', baseCpu: 9, baseMem: 41 },
  { hostname: 'LAB-PC-07', subnetId: 'subnet-01', ipBase: '192.168.10.16', os: 'macOS 14', baseCpu: 14, baseMem: 55 },
  { hostname: 'LAB-PC-08', subnetId: 'subnet-01', ipBase: '192.168.10.17', os: 'Windows 11', baseCpu: 11, baseMem: 47 },
  { hostname: 'CLAB-PC-01', subnetId: 'subnet-02', ipBase: '192.168.20.10', os: 'Windows 10', baseCpu: 18, baseMem: 55 },
  { hostname: 'CLAB-PC-02', subnetId: 'subnet-02', ipBase: '192.168.20.11', os: 'Windows 11', baseCpu: 10, baseMem: 42 },
  { hostname: 'CLAB-PC-03', subnetId: 'subnet-02', ipBase: '192.168.20.12', os: 'Ubuntu 22.04', baseCpu: 25, baseMem: 72 },
  { hostname: 'CLAB-PC-04', subnetId: 'subnet-02', ipBase: '192.168.20.13', os: 'Windows 10', baseCpu: 7, baseMem: 28 },
  { hostname: 'CLAB-PC-05', subnetId: 'subnet-02', ipBase: '192.168.20.14', os: 'Windows 11', baseCpu: 16, baseMem: 49 },
  { hostname: 'CLAB-PC-06', subnetId: 'subnet-02', ipBase: '192.168.20.15', os: 'Ubuntu 20.04', baseCpu: 21, baseMem: 63 },
  { hostname: 'CLAB-PC-07', subnetId: 'subnet-02', ipBase: '192.168.20.16', os: 'Windows 10', baseCpu: 12, baseMem: 39 },
  { hostname: 'CLAB-PC-08', subnetId: 'subnet-02', ipBase: '192.168.20.17', os: 'macOS 14', baseCpu: 13, baseMem: 51 },
  { hostname: 'ADMIN-PC-01', subnetId: 'subnet-03', ipBase: '192.168.30.10', os: 'Windows 11', baseCpu: 5, baseMem: 25 },
  { hostname: 'ADMIN-PC-02', subnetId: 'subnet-03', ipBase: '192.168.30.11', os: 'Windows 10', baseCpu: 7, baseMem: 33 },
  { hostname: 'ADMIN-PC-03', subnetId: 'subnet-03', ipBase: '192.168.30.12', os: 'Ubuntu 22.04', baseCpu: 9, baseMem: 41 },
  { hostname: 'ADMIN-PC-04', subnetId: 'subnet-03', ipBase: '192.168.30.13', os: 'Windows 11', baseCpu: 6, baseMem: 31 },
  { hostname: 'ADMIN-PC-05', subnetId: 'subnet-03', ipBase: '192.168.30.14', os: 'Windows 10', baseCpu: 8, baseMem: 37 },
  { hostname: 'ADMIN-PC-06', subnetId: 'subnet-03', ipBase: '192.168.30.15', os: 'macOS 14', baseCpu: 4, baseMem: 22 },
  { hostname: 'ADMIN-PC-07', subnetId: 'subnet-03', ipBase: '192.168.30.16', os: 'Windows 11', baseCpu: 11, baseMem: 44 },
  { hostname: 'ADMIN-PC-08', subnetId: 'subnet-03', ipBase: '192.168.30.17', os: 'Ubuntu 20.04', baseCpu: 14, baseMem: 56 },
];

export const HOSTS: Host[] = HOST_TEMPLATES.map((t, _) => ({
  host_id: 'NETPULSE-' + t.hostname,
  subnet_id: t.subnetId,
  hostname: t.hostname,
  status: 'online' as HostStatus,
  last_seen: now - 10000,
  last_ip: t.ipBase,
  first_seen: now - 172800000,
  created_at: now - 172800000,
  updated_at: now - 10000,
}));

// ---------------------------------------------------------------------------
// Metric generation
// ---------------------------------------------------------------------------

type HostProfile = {
  cpuTrend: number;
  memTrend: number;
  lastCpu: number;
  lastMem: number;
  lastDisk: number;
  lastRx: number;
  lastTx: number;
  lastLatency: number;
  lastLoss: number;
};

const hostProfiles = new Map<string, HostProfile>();

function getProfile(hostId: string): HostProfile {
  let profile = hostProfiles.get(hostId);
  if (!profile) {
    const tmpl = HOST_TEMPLATES.find((t) => 'NETPULSE-' + t.hostname === hostId);
    profile = {
      cpuTrend: (Math.random() - 0.5) * 0.4,
      memTrend: (Math.random() - 0.5) * 0.2,
      lastCpu: tmpl ? tmpl.baseCpu : 10,
      lastMem: tmpl ? tmpl.baseMem : 40,
      lastDisk: 35 + Math.random() * 10,
      lastRx: 0,
      lastTx: 0,
      lastLatency: 8 + Math.random() * 4,
      lastLoss: 0,
    };
    hostProfiles.set(hostId, profile);
  }
  return profile;
}

// Fault scenarios - controllable from a dev menu
export type FaultScenario = 'none' | 'cpu-spike' | 'memory-pressure' | 'disk-fill' | 'network-congestion' | 'gateway-failure' | 'host-offline' | 'host-recovery';

export interface SimulatorState {
  faultScenario: FaultScenario;
  faultTargetHost: string | null;
  faultTargetSubnet: string | null;
}

export const simulatorState: SimulatorState = {
  faultScenario: 'none',
  faultTargetHost: null,
  faultTargetSubnet: null,
};

const METRIC_IDS_LIST: MetricId[] = Object.values(METRIC_IDS);

function generateMetricPoint(
  hostId: string,
  metricId: MetricId,
  _timestamp: number,
): { value: number; unit: MetricUnit } {
  const profile = getProfile(hostId);
  const unit = METRIC_UNITS[metricId];

  // Check fault scenario overrides
  if (simulatorState.faultScenario !== 'none') {
    const isTargetHost = simulatorState.faultTargetHost === hostId;
    const isTargetSubnet = simulatorState.faultTargetSubnet
      ? HOSTS.find((h) => h.host_id === hostId)?.subnet_id === simulatorState.faultTargetSubnet
      : false;

    if (isTargetHost || isTargetSubnet) {
      switch (simulatorState.faultScenario) {
        case 'cpu-spike':
          if (metricId === METRIC_IDS.CPU_TOTAL) {
            return { value: 85 + Math.random() * 14, unit: 'percent' };
          }
          break;
        case 'memory-pressure':
          if (metricId === METRIC_IDS.MEM_USED_PCT) {
            return { value: 88 + Math.random() * 11, unit: 'percent' };
          }
          break;
        case 'disk-fill':
          if (metricId === METRIC_IDS.DISK_USED_PCT) {
            return { value: 92 + Math.random() * 7, unit: 'percent' };
          }
          break;
        case 'network-congestion':
          if (metricId === METRIC_IDS.NET_RX || metricId === METRIC_IDS.NET_TX) {
            return { value: 8000000 + Math.random() * 4000000, unit: 'bytes_per_second' };
          }
          break;
        case 'gateway-failure':
          if (metricId === METRIC_IDS.PROBE_LATENCY) {
            return { value: 400 + Math.random() * 600, unit: 'milliseconds' };
          }
          if (metricId === METRIC_IDS.PROBE_LOSS) {
            return { value: 15 + Math.random() * 10, unit: 'percent' };
          }
          break;
        case 'host-offline':
          if (metricId === METRIC_IDS.CPU_TOTAL || metricId === METRIC_IDS.MEM_USED_PCT) {
            return { value: 0, unit: 'percent' };
          }
          break;
      }
    }
  }

  switch (metricId) {
    case METRIC_IDS.CPU_TOTAL: {
      const drift = profile.cpuTrend * 0.3;
      const noise = (Math.random() - 0.5) * 6;
      let value = profile.lastCpu + drift + noise;
      if (Math.random() < 0.02) value += 30 + Math.random() * 20;
      value = Math.max(0, Math.min(100, value));
      profile.lastCpu = value;
      return { value: Math.round(value * 10) / 10, unit: 'percent' };
    }
    case METRIC_IDS.MEM_USED_PCT: {
      const drift = profile.memTrend * 0.2;
      const noise = (Math.random() - 0.5) * 3;
      let value = profile.lastMem + drift + noise;
      value = Math.max(0, Math.min(100, value));
      profile.lastMem = value;
      return { value: Math.round(value * 10) / 10, unit: 'percent' };
    }
    case METRIC_IDS.DISK_USED_PCT: {
      const growth = 0.001;
      const noise = (Math.random() - 0.5) * 0.5;
      let value = profile.lastDisk + growth + noise;
      value = Math.max(0, Math.min(100, value));
      profile.lastDisk = value;
      return { value: Math.round(value * 10) / 10, unit: 'percent' };
    }
    case METRIC_IDS.NET_RX: {
      const base = 500000 + Math.random() * 500000;
      const burst = Math.random() < 0.05 ? 3000000 + Math.random() * 5000000 : 0;
      return { value: Math.round(base + burst), unit: 'bytes_per_second' };
    }
    case METRIC_IDS.NET_TX: {
      const base = 300000 + Math.random() * 300000;
      const burst = Math.random() < 0.03 ? 2000000 + Math.random() * 4000000 : 0;
      return { value: Math.round(base + burst), unit: 'bytes_per_second' };
    }
    case METRIC_IDS.PROBE_LATENCY: {
      const base = 8 + Math.random() * 4;
      const spike = Math.random() < 0.03 ? 40 + Math.random() * 80 : 0;
      const value = Math.max(1, base + spike);
      profile.lastLatency = value;
      return { value: Math.round(value * 10) / 10, unit: 'milliseconds' };
    }
    case METRIC_IDS.PROBE_LOSS: {
      const burst = Math.random() < 0.02 ? 0.5 + Math.random() * 2 : 0;
      return { value: Math.round(burst * 100) / 100, unit: 'percent' };
    }
    case METRIC_IDS.PROBE_JITTER: {
      const value = Math.max(0.5, 1 + Math.random() * 2);
      return { value: Math.round(value * 10) / 10, unit: 'milliseconds' };
    }
    default:
      return { value: 0, unit };
  }
}

export function generateHostHistory(hostId: string): Array<{
  host_id: string;
  metric_id: MetricId;
  value: number;
  unit: MetricUnit;
  timestamp: number;
}> {
  const points: Array<{
    host_id: string;
    metric_id: MetricId;
    value: number;
    unit: MetricUnit;
    timestamp: number;
  }> = [];

  const startTime = now - 172800000;
  const stepMs = 5000;

  for (let ts = startTime; ts <= now; ts += stepMs) {
    for (const metricId of METRIC_IDS_LIST) {
      const { value, unit } = generateMetricPoint(hostId, metricId, ts);
      points.push({ host_id: hostId, metric_id: metricId, value, unit, timestamp: ts });
    }
  }

  return points;
}

export function getHostLatestMetrics(hostId: string): Record<MetricId, { value: number; unit: MetricUnit; timestamp: number }> {
  const result: Record<MetricId, { value: number; unit: MetricUnit; timestamp: number }> = {} as any;

  for (const metricId of METRIC_IDS_LIST) {
    const { value, unit } = generateMetricPoint(hostId, metricId, now);
    result[metricId] = { value, unit, timestamp: now };
  }

  return result;
}

export function getAllHostsWithMetrics(): Array<Host & {
  cpu?: number | null;
  mem?: number | null;
  disk?: number | null;
  rx?: number | null;
  tx?: number | null;
  latency?: number | null;
  loss?: number | null;
  jitter?: number | null;
}> {
  return HOSTS.map((host) => {
    const latest = getHostLatestMetrics(host.host_id);
    return {
      ...host,
      cpu: latest[METRIC_IDS.CPU_TOTAL]?.value ?? null,
      mem: latest[METRIC_IDS.MEM_USED_PCT]?.value ?? null,
      disk: latest[METRIC_IDS.DISK_USED_PCT]?.value ?? null,
      rx: latest[METRIC_IDS.NET_RX]?.value ?? null,
      tx: latest[METRIC_IDS.NET_TX]?.value ?? null,
      latency: latest[METRIC_IDS.PROBE_LATENCY]?.value ?? null,
      loss: latest[METRIC_IDS.PROBE_LOSS]?.value ?? null,
      jitter: latest[METRIC_IDS.PROBE_JITTER]?.value ?? null,
    };
  });
}

export function getHostsBySubnet(subnetId: string): Array<Host & {
  cpu?: number | null;
  mem?: number | null;
  disk?: number | null;
  rx?: number | null;
  tx?: number | null;
  latency?: number | null;
  loss?: number | null;
  jitter?: number | null;
}> {
  return getAllHostsWithMetrics().filter((h) => h.subnet_id === subnetId);
}

export function getHostsByStatus(status: HostStatus): Array<Host & {
  cpu?: number | null;
  mem?: number | null;
  disk?: number | null;
  rx?: number | null;
  tx?: number | null;
  latency?: number | null;
  loss?: number | null;
  jitter?: number | null;
}> {
  return getAllHostsWithMetrics().filter((h) => h.status === status);
}

export function getHostMetricsHistory(
  hostId: string,
  metricId: MetricId,
  from: number,
  to: number,
): Array<{ timestamp: number; value: number | null }> {
  const points: Array<{ timestamp: number; value: number | null }> = [];
  const stepMs = 5000;

  for (let ts = from; ts <= to; ts += stepMs) {
    const { value } = generateMetricPoint(hostId, metricId, ts);
    points.push({ timestamp: ts, value });
  }

  return points;
}
