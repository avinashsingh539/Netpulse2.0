import { useCallback, useEffect, useMemo, useState } from 'react';
import { liveDataSource } from '../data/api/client';
import type {
  NetworkHealthInterface,
  NetworkHealthMeasurement,
  NetworkHealthResponse,
  SubnetInterfaceInventory,
} from '../data/types';
import { formatTimestamp } from '../data/format';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge } from '../components/ui/PagePrimitives';

const rangeOptions = [
  { hours: 1, label: 'Last hour' },
  { hours: 6, label: 'Last 6 hours' },
  { hours: 24, label: 'Last 24 hours' },
  { hours: 168, label: 'Last 7 days' },
];

function measuredValue(measurement: NetworkHealthMeasurement | undefined, digits = 2) {
  if (!measurement) return '—';
  const unit = {
    bytes_per_second: 'B/s',
    milliseconds: 'ms',
    percent: '%',
    boolean: '',
  }[measurement.unit] ?? measurement.unit;
  const value = measurement.value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return `${value}${unit ? ` ${unit}` : ''}`;
}

function sampleTime(measurement: NetworkHealthMeasurement | undefined) {
  return measurement ? formatTimestamp(measurement.timestamp) : 'No sample';
}

function buildSubnetSummaries(interfaces: NetworkHealthInterface[]) {
  const summaries = new Map<string, {
    name: string;
    cidr: string;
    hosts: Set<string>;
    interfaces: Set<string>;
    up: number;
    down: number;
    unknown: number;
    gatewayResponding: number;
    gatewayNoReply: number;
    gatewayUnknown: number;
  }>();

  for (const item of interfaces) {
    const interfaceKey = `${item.host_id}:${item.interface_name}`;
    const associations = new Map(
      item.associations
        .filter(association => association.subnet_id)
        .map(association => [association.subnet_id!, association]),
    );
    for (const [subnetId, association] of associations) {
      let summary = summaries.get(subnetId);
      if (!summary) {
        summary = {
          name: association.name ?? subnetId,
          cidr: association.cidr ?? 'CIDR unknown',
          hosts: new Set(),
          interfaces: new Set(),
          up: 0,
          down: 0,
          unknown: 0,
          gatewayResponding: 0,
          gatewayNoReply: 0,
          gatewayUnknown: 0,
        };
        summaries.set(subnetId, summary);
      }
      if (summary.interfaces.has(interfaceKey)) continue;
      summary.interfaces.add(interfaceKey);
      summary.hosts.add(item.host_id);
      const link = item.measurements['net.interface_up'];
      if (!link) summary.unknown += 1;
      else if (link.value > 0) summary.up += 1;
      else summary.down += 1;

      const gateway = item.measurements['probe.gateway'];
      if (!gateway) summary.gatewayUnknown += 1;
      else if (gateway.value > 0) summary.gatewayResponding += 1;
      else summary.gatewayNoReply += 1;
    }
  }
  return [...summaries.entries()].map(([id, summary]) => ({ id, ...summary }));
}

export default function NetworkHealth() {
  const [hosts, setHosts] = useState<{ host_id: string; hostname: string }[]>([]);
  const [subnets, setSubnets] = useState<{ id: string; name: string; cidr: string }[]>([]);
  const [inventory, setInventory] = useState<SubnetInterfaceInventory[]>([]);
  const [metadataError, setMetadataError] = useState<string | null>(null);
  const [hostId, setHostId] = useState('');
  const [interfaceName, setInterfaceName] = useState('');
  const [subnetId, setSubnetId] = useState('');
  const [rangeHours, setRangeHours] = useState(1);
  const [data, setData] = useState<NetworkHealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void Promise.all([
      liveDataSource.listHosts(),
      liveDataSource.listSubnets(),
      liveDataSource.listSubnetInterfaces(),
    ]).then(([hostRows, subnetRows, interfaceRows]) => {
      if (!active) return;
      setHosts(hostRows.map(host => ({ host_id: host.host_id, hostname: host.hostname })));
      setSubnets(subnetRows.map(subnet => ({ id: subnet.id, name: subnet.name, cidr: subnet.cidr })));
      setInventory(interfaceRows);
      setMetadataError(null);
    }).catch(cause => {
      if (active) setMetadataError(cause instanceof Error ? cause.message : 'Unable to load network filters');
    });
    return () => { active = false; };
  }, []);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const to = Date.now();
      const result = await liveDataSource.getNetworkHealth({
        ...(hostId ? { host_id: hostId } : {}),
        ...(interfaceName ? { interface_name: interfaceName } : {}),
        ...(subnetId ? { subnet_id: subnetId } : {}),
        from: to - rangeHours * 60 * 60 * 1000,
        to,
      });
      setData(result);
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to read network measurements');
    } finally {
      setLoading(false);
    }
  }, [hostId, interfaceName, rangeHours, subnetId]);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 30000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const interfaceOptions = useMemo(() => inventory.filter(item =>
    (!hostId || item.host_id === hostId)
    && (!subnetId || item.associations.some(association => association.subnet_id === subnetId)),
  ), [hostId, inventory, subnetId]);
  const subnetSummaries = useMemo(
    () => buildSubnetSummaries(data?.interfaces ?? []),
    [data?.interfaces],
  );

  if (loading && !data) return <LoadingState label="Checking host network health…" />;

  return (
    <div>
      <PageHeader
        title="Network health"
        description="Agent-measured interface state, throughput and connectivity checks."
        action={
          <button
            type="button"
            onClick={() => void refresh()}
            disabled={loading}
            className="rounded-md border border-[var(--color-border)] px-3 py-2 text-sm text-[var(--color-text)] hover:bg-[var(--color-hover)] disabled:opacity-50"
          >
            {loading ? 'Refreshing…' : 'Refresh'}
          </button>
        }
      />

      {metadataError && <div className="mb-4"><ErrorState message={metadataError} /></div>}
      {error && <div className="mb-4"><ErrorState message={error} onRetry={() => void refresh()} /></div>}

      <Panel className="mb-5">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <label className="text-xs text-[var(--color-text-secondary)]">
            Host
            <select
              aria-label="Filter by host"
              value={hostId}
              onChange={event => { setHostId(event.target.value); setInterfaceName(''); }}
              className="mt-1 block w-full rounded-md border border-[var(--color-border)] bg-[var(--color-panel)] px-3 py-2 text-sm text-[var(--color-text)]"
            >
              <option value="">All hosts</option>
              {hosts.map(host => <option key={host.host_id} value={host.host_id}>{host.hostname}</option>)}
            </select>
          </label>
          <label className="text-xs text-[var(--color-text-secondary)]">
            Interface
            <select
              aria-label="Filter by interface"
              value={interfaceName}
              onChange={event => setInterfaceName(event.target.value)}
              disabled={!hostId}
              className="mt-1 block w-full rounded-md border border-[var(--color-border)] bg-[var(--color-panel)] px-3 py-2 text-sm text-[var(--color-text)] disabled:opacity-50"
            >
              <option value="">All interfaces</option>
              {interfaceOptions.map(item => (
                <option key={`${item.host_id}:${item.interface_name}`} value={item.interface_name}>
                  {item.interface_name}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs text-[var(--color-text-secondary)]">
            Subnet
            <select
              aria-label="Filter by subnet"
              value={subnetId}
              onChange={event => setSubnetId(event.target.value)}
              className="mt-1 block w-full rounded-md border border-[var(--color-border)] bg-[var(--color-panel)] px-3 py-2 text-sm text-[var(--color-text)]"
            >
              <option value="">All subnets</option>
              {subnets.map(subnet => <option key={subnet.id} value={subnet.id}>{subnet.name} · {subnet.cidr}</option>)}
            </select>
          </label>
          <label className="text-xs text-[var(--color-text-secondary)]">
            Time range
            <select
              aria-label="Filter by time range"
              value={rangeHours}
              onChange={event => setRangeHours(Number(event.target.value))}
              className="mt-1 block w-full rounded-md border border-[var(--color-border)] bg-[var(--color-panel)] px-3 py-2 text-sm text-[var(--color-text)]"
            >
              {rangeOptions.map(option => <option key={option.hours} value={option.hours}>{option.label}</option>)}
            </select>
          </label>
        </div>
      </Panel>

      <Panel
        title="Interface telemetry"
        subtitle="Latest real agent samples within the selected time range. RX/TX are per-interface counter deltas in bytes per second; link status comes from the operating system. Latency is mean ICMP round-trip time, packet loss is lost/sent across four echoes, and jitter is mean absolute RTT change between consecutive replies."
        className="mb-5"
      >
        {!data?.interfaces.length ? (
          <EmptyState
            title="No interface measurements in this range"
            description="Interface inventory and measurements appear after an agent reports them. Missing values are not estimated."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1180px] text-left text-xs">
              <thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                <tr>
                  {['HOST / INTERFACE', 'STATUS', 'IP / PREFIX', 'SUBNET', 'GATEWAY (ICMP)', 'RX (B/S)', 'TX (B/S)', 'LATENCY (MS)', 'JITTER (MS)', 'LOSS (%)'].map(label => (
                    <th key={label} className="px-3 py-3 font-medium">{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.interfaces.map(item => {
                  const metrics = item.measurements;
                  const link = metrics['net.interface_up'];
                  const gateway = metrics['probe.gateway'];
                  const subnetNames = [...new Set(item.associations
                    .filter(association => association.subnet_id)
                    .map(association => association.name ?? association.cidr ?? association.subnet_id!))];
                  const ipLabels = item.ip_addresses.map(ip => {
                    const association = item.associations.find(entry => entry.ip_address === ip);
                    return association?.prefix_length == null ? ip : `${ip}/${association.prefix_length}`;
                  });
                  return (
                    <tr key={`${item.host_id}:${item.interface_name}`} className="border-b border-[var(--color-border)]/70 align-top">
                      <td className="px-3 py-3">
                        <div className="font-medium">{item.hostname}</div>
                        <div className="mt-1 text-[var(--color-text-muted)]">{item.interface_name} · {item.adapter_class}</div>
                        <div className="mt-1"><StatusBadge status={item.host_status} /></div>
                      </td>
                      <td className="px-3 py-3">
                        <StatusBadge status={!link ? 'unknown' : link.value > 0 ? 'online' : 'offline'} />
                        <div className="mt-1 text-[10px] text-[var(--color-text-muted)]">{sampleTime(link)}</div>
                      </td>
                      <td className="px-3 py-3 font-mono">{ipLabels.length ? ipLabels.join(', ') : '—'}</td>
                      <td className="px-3 py-3">{subnetNames.length ? subnetNames.join(', ') : 'Unknown / unassigned'}</td>
                      <td className="px-3 py-3">
                        {gateway
                          ? <><div className="font-mono">{gateway.dimensions.target ?? 'Gateway target'}</div><StatusBadge status={gateway.value > 0 ? 'reachable' : 'unreachable'} /><div className="mt-1 text-[10px] text-[var(--color-text-muted)]">{sampleTime(gateway)}</div></>
                          : 'Not measured'}
                      </td>
                      <td className="px-3 py-3 font-mono">{measuredValue(metrics['net.rx'], 1)}</td>
                      <td className="px-3 py-3 font-mono">{measuredValue(metrics['net.tx'], 1)}</td>
                      <td className="px-3 py-3 font-mono">{measuredValue(metrics['probe.latency'])}</td>
                      <td className="px-3 py-3 font-mono">{measuredValue(metrics['probe.jitter'])}</td>
                      <td className="px-3 py-3 font-mono">{measuredValue(metrics['probe.loss'], 1)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel
        title="Subnet evidence summary"
        subtitle="Counts are observed interface and ICMP gateway-probe outcomes, not a composite health score."
        className="mb-5"
      >
        {!subnetSummaries.length ? (
          <EmptyState title="No subnet associations in the selected results" description="Unknown or incomplete prefixes are not assigned to a subnet." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-xs">
              <thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                <tr>
                  {['SUBNET', 'HOSTS', 'INTERFACES', 'LINK UP / DOWN / UNKNOWN', 'GATEWAY REPLY / NO REPLY / UNKNOWN'].map(label => (
                    <th key={label} className="px-3 py-3 font-medium">{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {subnetSummaries.map(summary => (
                  <tr key={summary.id} className="border-b border-[var(--color-border)]/70">
                    <td className="px-3 py-3"><div className="font-medium">{summary.name}</div><div className="font-mono text-[var(--color-text-muted)]">{summary.cidr}</div></td>
                    <td className="px-3 py-3">{summary.hosts.size}</td>
                    <td className="px-3 py-3">{summary.interfaces.size}</td>
                    <td className="px-3 py-3">{summary.up} / {summary.down} / {summary.unknown}</td>
                    <td className="px-3 py-3">{summary.gatewayResponding} / {summary.gatewayNoReply} / {summary.gatewayUnknown}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel
        title="Host connectivity checks"
        subtitle="DNS uses the configured system resolver through getaddrinfo; Internet connectivity is tested with a TCP connection to the configured endpoint."
      >
        {!data?.host_probes.length ? (
          <EmptyState title="No host connectivity samples in this range" description="DNS and Internet results are shown only after an agent reports measured checks." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[700px] text-left text-xs">
              <thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                <tr>
                  {['HOST', 'DNS QUERY', 'DNS RESULT', 'INTERNET TARGET', 'TCP RESULT'].map(label => (
                    <th key={label} className="px-3 py-3 font-medium">{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.host_probes.map(hostProbe => {
                  const dns = hostProbe.measurements['probe.dns'];
                  const internet = hostProbe.measurements['internet.check'];
                  return (
                    <tr key={hostProbe.host_id} className="border-b border-[var(--color-border)]/70">
                      <td className="px-3 py-3"><div className="font-medium">{hostProbe.hostname}</div><div className="font-mono text-[var(--color-text-muted)]">{hostProbe.host_id}</div></td>
                      <td className="px-3 py-3 font-mono">{dns?.dimensions.target ?? '—'}</td>
                      <td className="px-3 py-3">{dns ? <><StatusBadge status={dns.value > 0 ? 'resolved' : 'failed'} /><div className="mt-1 text-[10px] text-[var(--color-text-muted)]">{sampleTime(dns)}</div></> : 'Not measured'}</td>
                      <td className="px-3 py-3 font-mono">{internet?.dimensions.target ?? '—'}</td>
                      <td className="px-3 py-3">{internet ? <><StatusBadge status={internet.value > 0 ? 'reachable' : 'unreachable'} /><div className="mt-1 text-[10px] text-[var(--color-text-muted)]">{sampleTime(internet)}</div></> : 'Not measured'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-3 text-[10px] text-[var(--color-text-muted)]">
          ICMP replies can be filtered by host or network firewalls; a missed reply is evidence about that probe, not proof that the entire network is unavailable.
        </p>
      </Panel>
    </div>
  );
}
