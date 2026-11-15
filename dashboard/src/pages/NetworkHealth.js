import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useMemo, useState } from 'react';
import { liveDataSource } from '../data/api/client';
import { formatTimestamp } from '../data/format';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge } from '../components/ui/PagePrimitives';
const rangeOptions = [
    { hours: 1, label: 'Last hour' },
    { hours: 6, label: 'Last 6 hours' },
    { hours: 24, label: 'Last 24 hours' },
    { hours: 168, label: 'Last 7 days' },
];
function measuredValue(measurement, digits = 2) {
    if (!measurement)
        return '—';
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
function sampleTime(measurement) {
    return measurement ? formatTimestamp(measurement.timestamp) : 'No sample';
}
function buildSubnetSummaries(interfaces) {
    const summaries = new Map();
    for (const item of interfaces) {
        const interfaceKey = `${item.host_id}:${item.interface_name}`;
        const associations = new Map(item.associations
            .filter(association => association.subnet_id)
            .map(association => [association.subnet_id, association]));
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
            if (summary.interfaces.has(interfaceKey))
                continue;
            summary.interfaces.add(interfaceKey);
            summary.hosts.add(item.host_id);
            const link = item.measurements['net.interface_up'];
            if (!link)
                summary.unknown += 1;
            else if (link.value > 0)
                summary.up += 1;
            else
                summary.down += 1;
            const gateway = item.measurements['probe.gateway'];
            if (!gateway)
                summary.gatewayUnknown += 1;
            else if (gateway.value > 0)
                summary.gatewayResponding += 1;
            else
                summary.gatewayNoReply += 1;
        }
    }
    return [...summaries.entries()].map(([id, summary]) => ({ id, ...summary }));
}
export default function NetworkHealth() {
    const [hosts, setHosts] = useState([]);
    const [subnets, setSubnets] = useState([]);
    const [inventory, setInventory] = useState([]);
    const [metadataError, setMetadataError] = useState(null);
    const [hostId, setHostId] = useState('');
    const [interfaceName, setInterfaceName] = useState('');
    const [subnetId, setSubnetId] = useState('');
    const [rangeHours, setRangeHours] = useState(1);
    const [data, setData] = useState(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    useEffect(() => {
        let active = true;
        void Promise.all([
            liveDataSource.listHosts(),
            liveDataSource.listSubnets(),
            liveDataSource.listSubnetInterfaces(),
        ]).then(([hostRows, subnetRows, interfaceRows]) => {
            if (!active)
                return;
            setHosts(hostRows.map(host => ({ host_id: host.host_id, hostname: host.hostname })));
            setSubnets(subnetRows.map(subnet => ({ id: subnet.id, name: subnet.name, cidr: subnet.cidr })));
            setInventory(interfaceRows);
            setMetadataError(null);
        }).catch(cause => {
            if (active)
                setMetadataError(cause instanceof Error ? cause.message : 'Unable to load network filters');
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
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Unable to read network measurements');
        }
        finally {
            setLoading(false);
        }
    }, [hostId, interfaceName, rangeHours, subnetId]);
    useEffect(() => {
        void refresh();
        const timer = window.setInterval(() => void refresh(), 30000);
        return () => window.clearInterval(timer);
    }, [refresh]);
    const interfaceOptions = useMemo(() => inventory.filter(item => (!hostId || item.host_id === hostId)
        && (!subnetId || item.associations.some(association => association.subnet_id === subnetId))), [hostId, inventory, subnetId]);
    const subnetSummaries = useMemo(() => buildSubnetSummaries(data?.interfaces ?? []), [data?.interfaces]);
    if (loading && !data)
        return _jsx(LoadingState, { label: "Checking host network health\u2026" });
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Network health", description: "Agent-measured interface state, throughput and connectivity checks.", action: _jsx("button", { type: "button", onClick: () => void refresh(), disabled: loading, className: "rounded-md border border-[var(--color-border)] px-3 py-2 text-sm text-[var(--color-text)] hover:bg-[var(--color-hover)] disabled:opacity-50", children: loading ? 'Refreshing…' : 'Refresh' }) }), metadataError && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: metadataError }) }), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: error, onRetry: () => void refresh() }) }), _jsx(Panel, { className: "mb-5", children: _jsxs("div", { className: "grid gap-3 sm:grid-cols-2 xl:grid-cols-4", children: [_jsxs("label", { className: "text-xs text-[var(--color-text-secondary)]", children: ["Host", _jsxs("select", { "aria-label": "Filter by host", value: hostId, onChange: event => { setHostId(event.target.value); setInterfaceName(''); }, className: "mt-1 block w-full rounded-md border border-[var(--color-border)] bg-[var(--color-panel)] px-3 py-2 text-sm text-[var(--color-text)]", children: [_jsx("option", { value: "", children: "All hosts" }), hosts.map(host => _jsx("option", { value: host.host_id, children: host.hostname }, host.host_id))] })] }), _jsxs("label", { className: "text-xs text-[var(--color-text-secondary)]", children: ["Interface", _jsxs("select", { "aria-label": "Filter by interface", value: interfaceName, onChange: event => setInterfaceName(event.target.value), disabled: !hostId, className: "mt-1 block w-full rounded-md border border-[var(--color-border)] bg-[var(--color-panel)] px-3 py-2 text-sm text-[var(--color-text)] disabled:opacity-50", children: [_jsx("option", { value: "", children: "All interfaces" }), interfaceOptions.map(item => (_jsx("option", { value: item.interface_name, children: item.interface_name }, `${item.host_id}:${item.interface_name}`)))] })] }), _jsxs("label", { className: "text-xs text-[var(--color-text-secondary)]", children: ["Subnet", _jsxs("select", { "aria-label": "Filter by subnet", value: subnetId, onChange: event => setSubnetId(event.target.value), className: "mt-1 block w-full rounded-md border border-[var(--color-border)] bg-[var(--color-panel)] px-3 py-2 text-sm text-[var(--color-text)]", children: [_jsx("option", { value: "", children: "All subnets" }), subnets.map(subnet => _jsxs("option", { value: subnet.id, children: [subnet.name, " \u00B7 ", subnet.cidr] }, subnet.id))] })] }), _jsxs("label", { className: "text-xs text-[var(--color-text-secondary)]", children: ["Time range", _jsx("select", { "aria-label": "Filter by time range", value: rangeHours, onChange: event => setRangeHours(Number(event.target.value)), className: "mt-1 block w-full rounded-md border border-[var(--color-border)] bg-[var(--color-panel)] px-3 py-2 text-sm text-[var(--color-text)]", children: rangeOptions.map(option => _jsx("option", { value: option.hours, children: option.label }, option.hours)) })] })] }) }), _jsx(Panel, { title: "Interface telemetry", subtitle: "Latest real agent samples within the selected time range. RX/TX are per-interface counter deltas in bytes per second; link status comes from the operating system. Latency is mean ICMP round-trip time, packet loss is lost/sent across four echoes, and jitter is mean absolute RTT change between consecutive replies.", className: "mb-5", children: !data?.interfaces.length ? (_jsx(EmptyState, { title: "No interface measurements in this range", description: "Interface inventory and measurements appear after an agent reports them. Missing values are not estimated." })) : (_jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[1180px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsx("tr", { children: ['HOST / INTERFACE', 'STATUS', 'IP / PREFIX', 'SUBNET', 'GATEWAY (ICMP)', 'RX (B/S)', 'TX (B/S)', 'LATENCY (MS)', 'JITTER (MS)', 'LOSS (%)'].map(label => (_jsx("th", { className: "px-3 py-3 font-medium", children: label }, label))) }) }), _jsx("tbody", { children: data.interfaces.map(item => {
                                    const metrics = item.measurements;
                                    const link = metrics['net.interface_up'];
                                    const gateway = metrics['probe.gateway'];
                                    const subnetNames = [...new Set(item.associations
                                            .filter(association => association.subnet_id)
                                            .map(association => association.name ?? association.cidr ?? association.subnet_id))];
                                    const ipLabels = item.ip_addresses.map(ip => {
                                        const association = item.associations.find(entry => entry.ip_address === ip);
                                        return association?.prefix_length == null ? ip : `${ip}/${association.prefix_length}`;
                                    });
                                    return (_jsxs("tr", { className: "border-b border-[var(--color-border)]/70 align-top", children: [_jsxs("td", { className: "px-3 py-3", children: [_jsx("div", { className: "font-medium", children: item.hostname }), _jsxs("div", { className: "mt-1 text-[var(--color-text-muted)]", children: [item.interface_name, " \u00B7 ", item.adapter_class] }), _jsx("div", { className: "mt-1", children: _jsx(StatusBadge, { status: item.host_status }) })] }), _jsxs("td", { className: "px-3 py-3", children: [_jsx(StatusBadge, { status: !link ? 'unknown' : link.value > 0 ? 'online' : 'offline' }), _jsx("div", { className: "mt-1 text-[10px] text-[var(--color-text-muted)]", children: sampleTime(link) })] }), _jsx("td", { className: "px-3 py-3 font-mono", children: ipLabels.length ? ipLabels.join(', ') : '—' }), _jsx("td", { className: "px-3 py-3", children: subnetNames.length ? subnetNames.join(', ') : 'Unknown / unassigned' }), _jsx("td", { className: "px-3 py-3", children: gateway
                                                    ? _jsxs(_Fragment, { children: [_jsx("div", { className: "font-mono", children: gateway.dimensions.target ?? 'Gateway target' }), _jsx(StatusBadge, { status: gateway.value > 0 ? 'reachable' : 'unreachable' }), _jsx("div", { className: "mt-1 text-[10px] text-[var(--color-text-muted)]", children: sampleTime(gateway) })] })
                                                    : 'Not measured' }), _jsx("td", { className: "px-3 py-3 font-mono", children: measuredValue(metrics['net.rx'], 1) }), _jsx("td", { className: "px-3 py-3 font-mono", children: measuredValue(metrics['net.tx'], 1) }), _jsx("td", { className: "px-3 py-3 font-mono", children: measuredValue(metrics['probe.latency']) }), _jsx("td", { className: "px-3 py-3 font-mono", children: measuredValue(metrics['probe.jitter']) }), _jsx("td", { className: "px-3 py-3 font-mono", children: measuredValue(metrics['probe.loss'], 1) })] }, `${item.host_id}:${item.interface_name}`));
                                }) })] }) })) }), _jsx(Panel, { title: "Subnet evidence summary", subtitle: "Counts are observed interface and ICMP gateway-probe outcomes, not a composite health score.", className: "mb-5", children: !subnetSummaries.length ? (_jsx(EmptyState, { title: "No subnet associations in the selected results", description: "Unknown or incomplete prefixes are not assigned to a subnet." })) : (_jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[760px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsx("tr", { children: ['SUBNET', 'HOSTS', 'INTERFACES', 'LINK UP / DOWN / UNKNOWN', 'GATEWAY REPLY / NO REPLY / UNKNOWN'].map(label => (_jsx("th", { className: "px-3 py-3 font-medium", children: label }, label))) }) }), _jsx("tbody", { children: subnetSummaries.map(summary => (_jsxs("tr", { className: "border-b border-[var(--color-border)]/70", children: [_jsxs("td", { className: "px-3 py-3", children: [_jsx("div", { className: "font-medium", children: summary.name }), _jsx("div", { className: "font-mono text-[var(--color-text-muted)]", children: summary.cidr })] }), _jsx("td", { className: "px-3 py-3", children: summary.hosts.size }), _jsx("td", { className: "px-3 py-3", children: summary.interfaces.size }), _jsxs("td", { className: "px-3 py-3", children: [summary.up, " / ", summary.down, " / ", summary.unknown] }), _jsxs("td", { className: "px-3 py-3", children: [summary.gatewayResponding, " / ", summary.gatewayNoReply, " / ", summary.gatewayUnknown] })] }, summary.id))) })] }) })) }), _jsxs(Panel, { title: "Host connectivity checks", subtitle: "DNS uses the configured system resolver through getaddrinfo; Internet connectivity is tested with a TCP connection to the configured endpoint.", children: [!data?.host_probes.length ? (_jsx(EmptyState, { title: "No host connectivity samples in this range", description: "DNS and Internet results are shown only after an agent reports measured checks." })) : (_jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[700px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsx("tr", { children: ['HOST', 'DNS QUERY', 'DNS RESULT', 'INTERNET TARGET', 'TCP RESULT'].map(label => (_jsx("th", { className: "px-3 py-3 font-medium", children: label }, label))) }) }), _jsx("tbody", { children: data.host_probes.map(hostProbe => {
                                        const dns = hostProbe.measurements['probe.dns'];
                                        const internet = hostProbe.measurements['internet.check'];
                                        return (_jsxs("tr", { className: "border-b border-[var(--color-border)]/70", children: [_jsxs("td", { className: "px-3 py-3", children: [_jsx("div", { className: "font-medium", children: hostProbe.hostname }), _jsx("div", { className: "font-mono text-[var(--color-text-muted)]", children: hostProbe.host_id })] }), _jsx("td", { className: "px-3 py-3 font-mono", children: dns?.dimensions.target ?? '—' }), _jsx("td", { className: "px-3 py-3", children: dns ? _jsxs(_Fragment, { children: [_jsx(StatusBadge, { status: dns.value > 0 ? 'resolved' : 'failed' }), _jsx("div", { className: "mt-1 text-[10px] text-[var(--color-text-muted)]", children: sampleTime(dns) })] }) : 'Not measured' }), _jsx("td", { className: "px-3 py-3 font-mono", children: internet?.dimensions.target ?? '—' }), _jsx("td", { className: "px-3 py-3", children: internet ? _jsxs(_Fragment, { children: [_jsx(StatusBadge, { status: internet.value > 0 ? 'reachable' : 'unreachable' }), _jsx("div", { className: "mt-1 text-[10px] text-[var(--color-text-muted)]", children: sampleTime(internet) })] }) : 'Not measured' })] }, hostProbe.host_id));
                                    }) })] }) })), _jsx("p", { className: "mt-3 text-[10px] text-[var(--color-text-muted)]", children: "ICMP replies can be filtered by host or network firewalls; a missed reply is evidence about that probe, not proof that the entire network is unavailable." })] })] }));
}
