import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useCallback, useEffect, useState } from 'react';
import { Layers, Network, RefreshCw, Server, Wifi, Shield, Clock, Zap, Pencil, Save, X, Plus, CircleHelp } from 'lucide-react';
import { Link } from 'react-router-dom';
import { liveDataSource } from '../../data/api/client';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../../components/ui/PagePrimitives';
function SubnetSourceBadge({ source }) {
    const isAuto = source === 'auto';
    return (_jsxs("span", { className: `inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${isAuto
            ? 'bg-[var(--color-info-bg)] text-[var(--color-info)]'
            : 'bg-[var(--color-accent-bg)] text-[var(--color-accent)]'}`, children: [isAuto ? _jsx(Zap, { className: "h-2.5 w-2.5" }) : _jsx(Shield, { className: "h-2.5 w-2.5" }), isAuto ? 'Auto-discovered' : 'Manual'] }));
}
export function SubnetDashboard() {
    const [subnets, setSubnets] = useState([]);
    const [interfaces, setInterfaces] = useState([]);
    const [selectedId, setSelectedId] = useState('');
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [discovering, setDiscovering] = useState(false);
    const [discoverResult, setDiscoverResult] = useState(null);
    const [editing, setEditing] = useState(false);
    const [saving, setSaving] = useState(false);
    const [updatingPolicy, setUpdatingPolicy] = useState(null);
    const [subnetForm, setSubnetForm] = useState({ name: '', cidr: '', description: '', gateway: '' });
    const [creating, setCreating] = useState(false);
    const [showCreateForm, setShowCreateForm] = useState(false);
    const [newSubnet, setNewSubnet] = useState({ name: '', cidr: '', description: '' });
    const refresh = useCallback(async () => {
        try {
            const [nextSubnets, nextInterfaces] = await Promise.all([
                liveDataSource.listSubnets(),
                liveDataSource.listSubnetInterfaces(),
            ]);
            setSubnets(nextSubnets);
            setInterfaces(nextInterfaces);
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
    const selected = subnets.find(s => s.id === selectedId) ?? null;
    useEffect(() => {
        void refresh();
        const timer = window.setInterval(() => void refresh(), 15000);
        return () => window.clearInterval(timer);
    }, [refresh]);
    const handleDiscover = useCallback(async () => {
        setDiscovering(true);
        setDiscoverResult(null);
        try {
            const result = await liveDataSource.triggerSubnetDiscovery();
            setDiscoverResult(result);
            await refresh();
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Discovery failed.');
        }
        finally {
            setDiscovering(false);
        }
    }, [refresh]);
    const handleSaveSubnet = useCallback(async () => {
        if (!selected)
            return;
        setSaving(true);
        setError(null);
        try {
            await liveDataSource.updateSubnet(selected.id, {
                name: subnetForm.name,
                cidr: subnetForm.cidr,
                description: subnetForm.description || null,
                gateway: subnetForm.gateway || null,
            });
            setEditing(false);
            await refresh();
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Unable to save subnet configuration.');
        }
        finally {
            setSaving(false);
        }
    }, [refresh, selected, subnetForm]);
    const handleCreateSubnet = useCallback(async () => {
        setCreating(true);
        setError(null);
        try {
            const created = await liveDataSource.createSubnet({
                id: `manual-${crypto.randomUUID()}`,
                name: newSubnet.name,
                cidr: newSubnet.cidr,
                description: newSubnet.description || null,
            });
            setSelectedId(created.id);
            setNewSubnet({ name: '', cidr: '', description: '' });
            setShowCreateForm(false);
            await refresh();
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Unable to create subnet.');
        }
        finally {
            setCreating(false);
        }
    }, [newSubnet, refresh]);
    const handlePolicyChange = useCallback(async (adapter, enabled) => {
        const key = `${adapter.host_id}-${adapter.interface_name}`;
        setUpdatingPolicy(key);
        setError(null);
        try {
            await liveDataSource.updateInterfaceSubnetDiscovery(adapter.host_id, adapter.interface_name, enabled);
            await refresh();
        }
        catch (cause) {
            setError(cause instanceof Error ? cause.message : 'Unable to update adapter discovery policy.');
        }
        finally {
            setUpdatingPolicy(null);
        }
    }, [refresh]);
    if (loading)
        return _jsx(LoadingState, { label: "Loading subnet inventory\u2026" });
    return (_jsxs("div", { children: [_jsx(PageHeader, { title: "Subnet inventory", description: "Network segments discovered from interface data and manually configured.", action: _jsxs("div", { className: "flex items-center gap-2", children: [_jsxs("button", { onClick: () => setShowCreateForm(open => !open), className: "inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]", children: [_jsx(Plus, { className: "h-3.5 w-3.5" }), " Manual subnet"] }), _jsxs("button", { onClick: handleDiscover, disabled: discovering, className: "inline-flex items-center gap-2 rounded-md border border-[var(--color-info)] bg-[var(--color-info-bg)] px-3 py-2 text-xs text-[var(--color-info)] hover:opacity-90 disabled:opacity-50", children: [_jsx(Zap, { className: "h-3.5 w-3.5" }), discovering ? 'Discovering…' : 'Auto-discover'] }), _jsxs("button", { onClick: () => void refresh(), className: "inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]", children: [_jsx(RefreshCw, { className: "h-3.5 w-3.5" }), " Refresh"] })] }) }), discoverResult && (_jsxs("div", { className: "mb-4 rounded-md border border-[var(--color-info)] bg-[var(--color-info-bg)] p-3 text-xs text-[var(--color-info)]", children: ["Discovery processed ", discoverResult.interfaces_processed, " interface(s) and recorded ", discoverResult.updated, " host/address membership(s); ", discoverResult.discovered, " new subnet(s) found.", discoverResult.new_cidrs.length > 0 && (_jsx("span", { className: "ml-2 font-mono", children: discoverResult.new_cidrs.join(', ') }))] })), error && _jsx("div", { className: "mb-4", children: _jsx(ErrorState, { message: error, onRetry: () => void refresh() }) }), showCreateForm && (_jsxs(Panel, { title: "Add a manually configured subnet", subtitle: "Enter an IPv4 network and a display name.", children: [_jsxs("div", { className: "grid gap-3 md:grid-cols-3", children: [_jsxs("label", { className: "text-xs text-[var(--color-text-secondary)]", children: ["Network name", _jsx("input", { value: newSubnet.name, onChange: event => setNewSubnet(current => ({ ...current, name: event.target.value })), className: "mt-1 w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-[var(--color-text)]" })] }), _jsxs("label", { className: "text-xs text-[var(--color-text-secondary)]", children: ["Subnet CIDR", _jsx("input", { value: newSubnet.cidr, onChange: event => setNewSubnet(current => ({ ...current, cidr: event.target.value })), placeholder: "10.20.0.0/16", className: "mt-1 w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 font-mono text-[var(--color-text)]" })] }), _jsxs("label", { className: "text-xs text-[var(--color-text-secondary)]", children: ["Description", _jsx("input", { value: newSubnet.description, onChange: event => setNewSubnet(current => ({ ...current, description: event.target.value })), className: "mt-1 w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-[var(--color-text)]" })] })] }), _jsxs("div", { className: "mt-3 flex justify-end gap-2", children: [_jsx("button", { onClick: () => setShowCreateForm(false), className: "rounded border border-[var(--color-border)] px-3 py-2 text-xs", children: "Cancel" }), _jsx("button", { onClick: () => void handleCreateSubnet(), disabled: creating || !newSubnet.name.trim() || !newSubnet.cidr.trim(), className: "rounded bg-[var(--color-accent)] px-3 py-2 text-xs text-white disabled:opacity-50", children: creating ? 'Creating…' : 'Create subnet' })] })] })), _jsxs("div", { className: "grid grid-cols-1 gap-4 xl:grid-cols-[360px_minmax(0,1fr)]", children: [_jsx(Panel, { title: "Subnets", subtitle: `${subnets.length} subnet record(s)`, children: subnets.length === 0 ? (_jsx(EmptyState, { title: "No subnets found", description: "Click Auto-discover to detect subnets from agent interface data, or create a subnet manually via the API." })) : (_jsx("div", { className: "space-y-2", children: subnets.map(subnet => {
                                const active = selectedId === subnet.id;
                                const gateways = subnet.known_gateways?.length
                                    ? subnet.known_gateways
                                    : subnet.gateway ? [subnet.gateway] : [];
                                return (_jsxs("button", { onClick: () => setSelectedId(subnet.id), className: `w-full rounded-lg border p-3 text-left transition-colors ${active
                                        ? 'border-[var(--color-accent)] bg-[var(--color-accent-bg)]'
                                        : 'border-[var(--color-border)] hover:bg-[var(--color-hover)]'}`, children: [_jsxs("div", { className: "flex items-center justify-between gap-2", children: [_jsx("span", { className: "text-sm font-semibold truncate", children: subnet.name }), _jsx(SubnetSourceBadge, { source: subnet.discovery_source ?? 'manual' })] }), _jsxs("div", { className: "mt-1 flex items-center gap-2 text-xs text-[var(--color-text-secondary)]", children: [_jsx(Layers, { className: "h-3 w-3 shrink-0" }), _jsx("span", { className: "font-mono", children: subnet.cidr })] }), gateways.length > 0 && (_jsxs("div", { className: "mt-1 flex items-center gap-2 text-xs text-[var(--color-text-muted)]", children: [_jsx(Network, { className: "h-3 w-3 shrink-0" }), "GW: ", gateways.join(', ')] })), _jsxs("div", { className: "mt-2 flex gap-3 text-[10px]", children: [_jsxs("span", { className: "text-[var(--color-success)]", children: [subnet.online_count ?? 0, " online"] }), _jsxs("span", { className: "text-[var(--color-warning)]", children: [subnet.stale_count ?? 0, " stale"] }), _jsxs("span", { className: "text-[var(--color-critical)]", children: [subnet.offline_count ?? 0, " offline"] }), _jsxs("span", { className: "text-[var(--color-text-muted)]", children: [subnet.unknown_count ?? 0, " unknown"] })] })] }, subnet.id));
                            }) })) }), _jsx("div", { className: "space-y-4", children: selected ? (_jsxs(_Fragment, { children: [_jsxs(Panel, { title: selected.name, subtitle: `${selected.cidr}${selected.description ? ` · ${selected.description}` : ''}`, children: [_jsx("div", { className: "mb-4 flex justify-end", children: editing ? (_jsxs("div", { className: "flex gap-2", children: [_jsxs("button", { onClick: () => setEditing(false), className: "inline-flex items-center gap-1 rounded border border-[var(--color-border)] px-3 py-1.5 text-xs", children: [_jsx(X, { className: "h-3 w-3" }), "Cancel"] }), _jsxs("button", { onClick: () => void handleSaveSubnet(), disabled: saving, className: "inline-flex items-center gap-1 rounded bg-[var(--color-accent)] px-3 py-1.5 text-xs text-white disabled:opacity-50", children: [_jsx(Save, { className: "h-3 w-3" }), saving ? 'Saving…' : 'Save configuration'] })] })) : (_jsxs("button", { onClick: () => {
                                                    setSubnetForm({
                                                        name: selected.name,
                                                        cidr: selected.cidr,
                                                        description: selected.description ?? '',
                                                        gateway: selected.gateway ?? '',
                                                    });
                                                    setEditing(true);
                                                }, className: "inline-flex items-center gap-1 rounded border border-[var(--color-border)] px-3 py-1.5 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]", children: [_jsx(Pencil, { className: "h-3 w-3" }), "Edit network"] })) }), editing && (_jsx("div", { className: "mb-4 grid gap-3 md:grid-cols-2", children: [
                                                ['name', 'Network name'],
                                                ['cidr', 'Subnet CIDR'],
                                                ['description', 'Description'],
                                                ['gateway', 'Known gateway'],
                                            ].map(([field, label]) => (_jsxs("label", { className: "text-xs text-[var(--color-text-secondary)]", children: [label, _jsx("input", { value: subnetForm[field], onChange: event => setSubnetForm(current => ({ ...current, [field]: event.target.value })), className: "mt-1 w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 font-mono text-[var(--color-text)]" })] }, field))) })), _jsx("div", { className: "mb-4 grid grid-cols-2 gap-3 md:grid-cols-5", children: [
                                                ['Hosts', selected.host_count ?? 0, Server],
                                                ['Online', selected.online_count ?? 0, Wifi],
                                                ['Stale', selected.stale_count ?? 0, Clock],
                                                ['Offline', selected.offline_count ?? 0, Layers],
                                                ['Unknown', selected.unknown_count ?? 0, CircleHelp],
                                            ].map(([label, value, Icon]) => {
                                                const MetricIcon = Icon;
                                                return (_jsxs("div", { className: "rounded-lg border border-[var(--color-border)] p-3", children: [_jsxs("div", { className: "flex items-center gap-2 text-xs text-[var(--color-text-muted)]", children: [_jsx(MetricIcon, { className: "h-3.5 w-3.5" }), String(label)] }), _jsx("div", { className: "mt-2 font-mono text-2xl font-semibold", children: String(value) })] }, String(label)));
                                            }) }), _jsxs("dl", { className: "mb-4 grid grid-cols-2 gap-x-6 gap-y-2 text-xs md:grid-cols-3", children: [_jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "CIDR" }), _jsx("dd", { className: "font-mono", children: selected.cidr })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Discovery" }), _jsx("dd", { children: _jsx(SubnetSourceBadge, { source: selected.discovery_source ?? 'manual' }) })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Known gateway" }), _jsx("dd", { className: "font-mono", children: selected.known_gateways?.length ? selected.known_gateways.join(', ') : selected.gateway ?? 'Unknown' })] }), _jsxs("div", { children: [_jsx("dt", { className: "text-[var(--color-text-muted)]", children: "Last discovery" }), _jsx("dd", { children: formatTimestamp(selected.last_discovered_at ?? selected.discovered_at) })] })] }), _jsxs("div", { className: "rounded border border-[var(--color-border)] p-3 text-xs", children: [_jsx("div", { className: "font-medium", children: "Network health" }), _jsx("p", { className: "mt-1 text-[var(--color-text-muted)]", children: selected.health_summary?.detail ?? 'No measured network health summary is available.' })] })] }), _jsx(Panel, { title: "Hosts", subtitle: "Hosts with an interface membership in this subnet", children: !selected.hosts || selected.hosts.length === 0 ? (_jsx(EmptyState, { title: "No hosts assigned", description: "Hosts will appear here when their interface reports an IP in this subnet." })) : (_jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[500px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsxs("tr", { children: [_jsx("th", { className: "px-3 py-3", children: "HOST" }), _jsx("th", { className: "px-3 py-3", children: "STATUS" }), _jsx("th", { className: "px-3 py-3", children: "IP" }), _jsx("th", { className: "px-3 py-3", children: "LAST SEEN" })] }) }), _jsx("tbody", { children: selected.hosts.map(host => (_jsxs("tr", { className: "border-b border-[var(--color-border)]/70", children: [_jsxs("td", { className: "px-3 py-3", children: [_jsx(Link, { to: `/devices/${encodeURIComponent(host.host_id)}`, className: "font-medium text-[var(--color-accent)] hover:underline", children: host.hostname }), _jsx("div", { className: "mt-0.5 font-mono text-[10px] text-[var(--color-text-muted)]", children: host.host_id })] }), _jsx("td", { className: "px-3 py-3", children: _jsx(StatusBadge, { status: host.status }) }), _jsx("td", { className: "px-3 py-3 font-mono", children: host.last_ip ?? '—' }), _jsx("td", { className: "px-3 py-3 text-[var(--color-text-secondary)]", children: host.last_seen ? formatTimestamp(host.last_seen) : '—' })] }, host.host_id))) })] }) })) }), selected.interfaces && selected.interfaces.length > 0 && (_jsx(Panel, { title: "Interface memberships", subtitle: "Interfaces that contribute to this subnet", children: _jsx("div", { className: "space-y-1", children: selected.interfaces.map(iface => (_jsxs("div", { className: "flex items-center justify-between rounded border border-[var(--color-border)] px-3 py-2 text-xs", children: [_jsxs("div", { children: [_jsx("span", { className: "font-medium", children: iface.hostname ?? iface.host_id }), _jsx("span", { className: "mx-2 text-[var(--color-text-muted)]", children: "\u00B7" }), _jsx("span", { className: "font-mono", children: iface.interface_name }), _jsx("span", { className: "ml-2 text-[var(--color-text-muted)]", children: iface.adapter_class ?? iface.interface_type ?? 'unknown' })] }), _jsxs("div", { className: "flex items-center gap-4 text-[var(--color-text-secondary)]", children: [_jsx("span", { className: "font-mono", children: iface.ip_address }), _jsx("span", { className: "text-[var(--color-text-muted)]", children: formatTimestamp(iface.discovered_at) })] })] }, `${iface.host_id}-${iface.interface_name}-${iface.ip_address}`))) }) }))] })) : (_jsx(Panel, { title: "Subnet detail", subtitle: "Select a subnet to inspect it.", children: _jsx(EmptyState, { title: "No subnet selected" }) })) })] }), _jsx("div", { className: "mt-4", children: _jsx(Panel, { title: "Interface discovery policy", subtitle: "Subnet CIDRs are calculated only from reported IPv4 prefixes or netmasks. Virtual adapters are excluded by default.", children: interfaces.length === 0 ? (_jsx(EmptyState, { title: "No interface inventory", description: "Interfaces appear after an enrolled agent reports its real network configuration." })) : (_jsx("div", { className: "overflow-x-auto", children: _jsxs("table", { className: "w-full min-w-[780px] text-left text-xs", children: [_jsx("thead", { className: "border-b border-[var(--color-border)] text-[var(--color-text-muted)]", children: _jsxs("tr", { children: [_jsx("th", { className: "px-3 py-3", children: "HOST / INTERFACE" }), _jsx("th", { className: "px-3 py-3", children: "CLASS" }), _jsx("th", { className: "px-3 py-3", children: "ADDRESS / CIDR" }), _jsx("th", { className: "px-3 py-3", children: "SUBNET ASSOCIATION" }), _jsx("th", { className: "px-3 py-3", children: "DISCOVERY" })] }) }), _jsx("tbody", { children: interfaces.flatMap(adapter => (adapter.associations.length > 0
                                        ? adapter.associations
                                        : [{ ip_address: 'No IPv4 address', prefix_length: null, cidr: null, status: 'unknown' }]).map(association => {
                                        const key = `${adapter.host_id}-${adapter.interface_name}`;
                                        const associationText = association.status === 'associated'
                                            ? `${association.name ?? association.cidr} (${association.cidr})`
                                            : association.status === 'excluded'
                                                ? `Excluded by adapter policy${association.cidr ? ` · ${association.cidr}` : ''}`
                                                : association.cidr
                                                    ? `Not associated · ${association.cidr}`
                                                    : association.status === 'link_local'
                                                        ? 'Excluded · link-local/APIPA'
                                                        : association.status === 'loopback'
                                                            ? 'Excluded · loopback'
                                                            : 'Unknown · no usable IPv4 prefix/netmask';
                                        return (_jsxs("tr", { className: "border-b border-[var(--color-border)]/70", children: [_jsxs("td", { className: "px-3 py-3", children: [_jsx("div", { className: "font-medium", children: adapter.hostname ?? adapter.host_id }), _jsx("div", { className: "mt-0.5 font-mono text-[var(--color-text-muted)]", children: adapter.interface_name })] }), _jsxs("td", { className: "px-3 py-3", children: [adapter.adapter_class, " \u00B7 ", adapter.interface_type] }), _jsxs("td", { className: "px-3 py-3 font-mono", children: [association.ip_address, association.prefix_length !== null ? `/${association.prefix_length}` : ''] }), _jsx("td", { className: "px-3 py-3 text-[var(--color-text-secondary)]", children: associationText }), _jsx("td", { className: "px-3 py-3", children: _jsxs("label", { className: "inline-flex items-center gap-2", children: [_jsx("input", { type: "checkbox", checked: adapter.subnet_discovery_enabled, disabled: updatingPolicy === key, onChange: event => void handlePolicyChange(adapter, event.target.checked) }), _jsx("span", { children: updatingPolicy === key ? 'Updating…' : adapter.subnet_discovery_enabled ? 'Included' : 'Excluded' })] }) })] }, `${key}-${association.ip_address}`));
                                    })) })] }) })) }) })] }));
}
export default SubnetDashboard;
