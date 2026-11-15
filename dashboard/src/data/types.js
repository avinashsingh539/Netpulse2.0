// Shared TypeScript types for NetPulse 2.0.
// These must match the V2 backend API contracts exactly.
// All timestamps are UTC epoch milliseconds (integer).
// Canonical metric identifiers - must match backend VALID_METRIC_IDS
export const METRIC_IDS = {
    CPU_TOTAL: 'cpu.total',
    MEM_USED_PCT: 'mem.used_pct',
    DISK_USED_PCT: 'disk.used_pct',
    NET_RX: 'net.rx',
    NET_TX: 'net.tx',
    NET_INTERFACE_UP: 'net.interface_up',
    PROBE_LATENCY: 'probe.latency',
    PROBE_LOSS: 'probe.loss',
    PROBE_JITTER: 'probe.jitter',
};
export const METRIC_UNITS = {
    [METRIC_IDS.CPU_TOTAL]: 'percent',
    [METRIC_IDS.MEM_USED_PCT]: 'percent',
    [METRIC_IDS.DISK_USED_PCT]: 'percent',
    [METRIC_IDS.NET_RX]: 'bytes_per_second',
    [METRIC_IDS.NET_TX]: 'bytes_per_second',
    [METRIC_IDS.NET_INTERFACE_UP]: 'boolean',
    [METRIC_IDS.PROBE_LATENCY]: 'milliseconds',
    [METRIC_IDS.PROBE_LOSS]: 'percent',
    [METRIC_IDS.PROBE_JITTER]: 'milliseconds',
};
// Display names for metrics
export const METRIC_DISPLAY_NAMES = {
    [METRIC_IDS.CPU_TOTAL]: 'CPU Total',
    [METRIC_IDS.MEM_USED_PCT]: 'Memory Used',
    [METRIC_IDS.DISK_USED_PCT]: 'Disk Used',
    [METRIC_IDS.NET_RX]: 'Network RX',
    [METRIC_IDS.NET_TX]: 'Network TX',
    [METRIC_IDS.NET_INTERFACE_UP]: 'Network Interface Status',
    [METRIC_IDS.PROBE_LATENCY]: 'Probe Latency',
    [METRIC_IDS.PROBE_LOSS]: 'Probe Packet Loss',
    [METRIC_IDS.PROBE_JITTER]: 'Probe Jitter',
};
