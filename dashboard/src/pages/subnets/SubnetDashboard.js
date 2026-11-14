import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Layers, RefreshCw, Server } from 'lucide-react';
import { Link } from 'react-router-dom';
import { liveDataSource } from '../../data/api/client';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge } from '../../components/ui/PagePrimitives';
export function SubnetDashboard() {
    const [subnets, setSubnets] = useState([]);
    const [hosts, setHosts] = useState([]);
    const [selectedId, setSelectedId] = useState('');
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const refresh = useCallback(async () => {
        try {
            const [nextSubnets, nextHosts] = await Promise.all([liveDataSource.listSubnets(), liveDataSource.listHosts()]);
            setSubnets(nextSubnets);
            setHosts(nextHosts);
            setSelectedId(current => current || nextSubnets[0]?.id || '');
            setError(null);
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Unable to load subnet inventory.');
        }
        finally {
            setLoading(false);
        }
    }, []);
    useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 10000); return () => window.clearInterval(timer); }, [refresh]);
    const selected = subnets.find(subnet => subnet.id === selectedId) ?? null;
    const subnetHosts = useMemo(() => hosts.filter(host => host.subnet_id === selectedId), [hosts, selectedId]);
    const counts = useMemo(() => ({
        online: subnetHosts.filter(host => host.status === 'online').length,
        stale: subnetHosts.filter(host => host.status === 'stale').length,
        offline: subnetHosts.filter(host => host.status === 'offline').length,
        unknown: subnetHosts.filter(host => host.status === 'unknown').length,
    }), [subnetHosts]);
    if (loading)
        return _jsx(LoadingState, { label: "Loading subnet inventory\u2026" });
    return _jsxs("div", { children: [_jsx(PageHeader, { title: "Subnet inventory", description: "Group monitored hosts by configured network segment.", action: _jsxs("button", { onClick: () => void refresh(), className: "inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]", children: [_jsx(RefreshCw, { className: "h-3.5 w-3.5" }), "Refresh"] }) }), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: error, onRetry: () => void refresh() }) }), _jsxs("div", { className: "grid grid-cols-1 gap-4 xl:grid-cols-[340px_minmax(0,1fr)]", children: [_jsx(Panel, { title: "Configured subnets", subtitle: `${subnets.length} subnet records`, children: subnets.length === 0 ? _jsx(EmptyState, { title: "No subnets configured", description: "Subnet groups appear when configured in the NetPulse inventory." }) : _jsx("div", { className: "space-y-2", children: subnets.map(subnet => {
                                const members = hosts.filter(host => host.subnet_id === subnet.id);
                                const active = selectedId === subnet.id;
                                return _jsxs("button", { onClick: () => setSelectedId(subnet.id), className: `w-full rounded-lg border p-3 text-left transition-colors ${active ? 'border-[var(--color-accent)] bg-[var(--color-accent-bg)]' : 'border-[var(--color-border)] hover:bg-[var(--color-hover)]'}`, children: [_jsxs("div", { className: "flex items-center justify-between gap-2", children: [_jsx("span", { className: "text-sm font-semibold", children: subnet.name }), _jsxs("span", { className: "font-mono text-[10px] text-[var(--color-text-muted)]", children: [members.length, " hosts"] })] }), _jsxs("div", { className: "mt-1 flex items-center gap-2 text-xs text-[var(--color-text-secondary)]", children: [_jsx(Layers, { className: "h-3 w-3" }), subnet.cidr] }), _jsxs("div", { className: "mt-2 flex gap-2 text-[10px]", children: [_jsxs("span", { className: "text-[var(--color-success)]", children: [members.filter(host => host.status === 'online').length, " online"] }), _jsxs("span", { className: "text-[var(--color-warning)]", children: [members.filter(host => host.status === 'stale').length, " stale"] }), _jsxs("span", { className: "text-[var(--color-critical)]", children: [members.filter(host => host.status === 'offline').length, " offline"] })] })] }, subnet.id);
                            }) }) }), _jsx(Panel, { title: selected?.name ?? 'Select a subnet', subtitle: selected ? `${selected.cidr}${selected.description ? ` · ${selected.description}` : ''}` : 'Choose a subnet to inspect its hosts.', children: !selected ? _jsx(EmptyState, { title: "No subnet selected" }) : _jsxs(_Fragment, { children: [_jsx("div", { className: "mb-4 grid grid-cols-2 gap-3 md:grid-cols-4", children: [['Total hosts', subnetHosts.length, Server], ['Online', counts.online, Server], ['Stale', counts.stale, Layers], ['Offline', counts.offline + counts.unknown, Layers]].map(([label, value, Icon]) => {
                                        const MetricIcon = Icon;
                                        return _jsxs("div", { className: "rounded-lg border border-[var(--color-border)] p-3", children: [_jsxs("div", { className: "flex items-center gap-2 text-xs text-[var(--color-text-muted)]", children: [_jsx(MetricIcon, { className: "h-3.5 w-3.5" }), String(label)] }), _jsx("div", { className: "mt-2 font-mono text-2xl font-semibold", children: String(value) })] }, String(label));
                                    }) }), subnetHosts.length === 0 ? _jsx(EmptyState, { title: "No hosts assigned", description: "Hosts are associated with a subnet through their inventory record." }) : _jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[620px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsxs("tr", { children: [_jsx("th", { className: "px-3 py-3", children: "HOST" }), _jsx("th", { className: "px-3 py-3", children: "STATUS" }), _jsx("th", { className: "px-3 py-3", children: "LAST IP" }), _jsx("th", { className: "px-3 py-3", children: "LAST SEEN" })] }) }), _jsx("tbody", { children: subnetHosts.map(host => _jsxs("tr", { className: "border-b border-[var(--color-border)]/70", children: [_jsxs("td", { className: "px-3 py-3", children: [_jsx(Link, { to: `/devices/${encodeURIComponent(host.host_id)}`, className: "font-medium text-[var(--color-accent)] hover:underline", children: host.hostname }), _jsx("div", { className: "mt-1 font-mono text-[10px] text-[var(--color-text-muted)]", children: host.host_id })] }), _jsx("td", { className: "px-3 py-3", children: _jsx(StatusBadge, { status: host.status }) }), _jsx("td", { className: "px-3 py-3 font-mono", children: host.last_ip ?? '—' }), _jsx("td", { className: "px-3 py-3 text-[var(--color-text-secondary)]", children: host.last_seen ? new Date(host.last_seen).toLocaleString() : '—' })] }, host.host_id)) })] }) })] }) })] })] });
}
export default SubnetDashboard;
