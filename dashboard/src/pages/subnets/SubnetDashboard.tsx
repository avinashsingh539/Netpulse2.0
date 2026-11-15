import { useCallback, useEffect, useState } from 'react';
import { Layers, Network, RefreshCw, Server, Wifi, Shield, Clock, Zap, Pencil, Save, X, Plus, CircleHelp } from 'lucide-react';
import { Link } from 'react-router-dom';
import { liveDataSource } from '../../data/api/client';
import type { Subnet, SubnetInterfaceInventory } from '../../data/types';
import { EmptyState, ErrorState, LoadingState, PageHeader, Panel, StatusBadge, formatTimestamp } from '../../components/ui/PagePrimitives';

function SubnetSourceBadge({ source }: { source: string }) {
  const isAuto = source === 'auto';
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
      isAuto
        ? 'bg-[var(--color-info-bg)] text-[var(--color-info)]'
        : 'bg-[var(--color-accent-bg)] text-[var(--color-accent)]'
    }`}>
      {isAuto ? <Zap className="h-2.5 w-2.5" /> : <Shield className="h-2.5 w-2.5" />}
      {isAuto ? 'Auto-discovered' : 'Manual'}
    </span>
  );
}

export function SubnetDashboard() {
  const [subnets, setSubnets] = useState<Subnet[]>([]);
  const [interfaces, setInterfaces] = useState<SubnetInterfaceInventory[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [discovering, setDiscovering] = useState(false);
  const [discoverResult, setDiscoverResult] = useState<{ discovered: number; updated: number; new_cidrs: string[]; interfaces_processed: number } | null>(null);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [updatingPolicy, setUpdatingPolicy] = useState<string | null>(null);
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
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to load subnet inventory.');
    } finally {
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
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Discovery failed.');
    } finally {
      setDiscovering(false);
    }
  }, [refresh]);

  const handleSaveSubnet = useCallback(async () => {
    if (!selected) return;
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
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save subnet configuration.');
    } finally {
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
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to create subnet.');
    } finally {
      setCreating(false);
    }
  }, [newSubnet, refresh]);

  const handlePolicyChange = useCallback(async (
    adapter: SubnetInterfaceInventory,
    enabled: boolean,
  ) => {
    const key = `${adapter.host_id}-${adapter.interface_name}`;
    setUpdatingPolicy(key);
    setError(null);
    try {
      await liveDataSource.updateInterfaceSubnetDiscovery(adapter.host_id, adapter.interface_name, enabled);
      await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to update adapter discovery policy.');
    } finally {
      setUpdatingPolicy(null);
    }
  }, [refresh]);

  if (loading) return <LoadingState label="Loading subnet inventory…" />;

  return (
    <div>
      <PageHeader
        title="Subnet inventory"
        description="Network segments discovered from interface data and manually configured."
        action={
          <div className="flex items-center gap-2">
            <button
              onClick={() => setShowCreateForm(open => !open)}
              className="inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]"
            >
              <Plus className="h-3.5 w-3.5" /> Manual subnet
            </button>
            <button
              onClick={handleDiscover}
              disabled={discovering}
              className="inline-flex items-center gap-2 rounded-md border border-[var(--color-info)] bg-[var(--color-info-bg)] px-3 py-2 text-xs text-[var(--color-info)] hover:opacity-90 disabled:opacity-50"
            >
              <Zap className="h-3.5 w-3.5" />
              {discovering ? 'Discovering…' : 'Auto-discover'}
            </button>
            <button
              onClick={() => void refresh()}
              className="inline-flex items-center gap-2 rounded-md border border-[var(--color-border)] px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </button>
          </div>
        }
      />

      {discoverResult && (
        <div className="mb-4 rounded-md border border-[var(--color-info)] bg-[var(--color-info-bg)] p-3 text-xs text-[var(--color-info)]">
          Discovery processed {discoverResult.interfaces_processed} interface(s) and recorded {discoverResult.updated} host/address membership(s); {discoverResult.discovered} new subnet(s) found.
          {discoverResult.new_cidrs.length > 0 && (
            <span className="ml-2 font-mono">{discoverResult.new_cidrs.join(', ')}</span>
          )}
        </div>
      )}

      {error && <div className="mb-4"><ErrorState message={error} onRetry={() => void refresh()} /></div>}

      {showCreateForm && (
        <Panel title="Add a manually configured subnet" subtitle="Enter an IPv4 network and a display name.">
          <div className="grid gap-3 md:grid-cols-3">
            <label className="text-xs text-[var(--color-text-secondary)]">
              Network name
              <input value={newSubnet.name} onChange={event => setNewSubnet(current => ({ ...current, name: event.target.value }))} className="mt-1 w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-[var(--color-text)]" />
            </label>
            <label className="text-xs text-[var(--color-text-secondary)]">
              Subnet CIDR
              <input value={newSubnet.cidr} onChange={event => setNewSubnet(current => ({ ...current, cidr: event.target.value }))} placeholder="10.20.0.0/16" className="mt-1 w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 font-mono text-[var(--color-text)]" />
            </label>
            <label className="text-xs text-[var(--color-text-secondary)]">
              Description
              <input value={newSubnet.description} onChange={event => setNewSubnet(current => ({ ...current, description: event.target.value }))} className="mt-1 w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-[var(--color-text)]" />
            </label>
          </div>
          <div className="mt-3 flex justify-end gap-2">
            <button onClick={() => setShowCreateForm(false)} className="rounded border border-[var(--color-border)] px-3 py-2 text-xs">Cancel</button>
            <button onClick={() => void handleCreateSubnet()} disabled={creating || !newSubnet.name.trim() || !newSubnet.cidr.trim()} className="rounded bg-[var(--color-accent)] px-3 py-2 text-xs text-white disabled:opacity-50">
              {creating ? 'Creating…' : 'Create subnet'}
            </button>
          </div>
        </Panel>
      )}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[360px_minmax(0,1fr)]">
        {/* Subnet list */}
        <Panel title="Subnets" subtitle={`${subnets.length} subnet record(s)`}>
          {subnets.length === 0 ? (
            <EmptyState
              title="No subnets found"
              description="Click Auto-discover to detect subnets from agent interface data, or create a subnet manually via the API."
            />
          ) : (
            <div className="space-y-2">
              {subnets.map(subnet => {
                const active = selectedId === subnet.id;
                const gateways = subnet.known_gateways?.length
                  ? subnet.known_gateways
                  : subnet.gateway ? [subnet.gateway] : [];
                return (
                  <button
                    key={subnet.id}
                    onClick={() => setSelectedId(subnet.id)}
                    className={`w-full rounded-lg border p-3 text-left transition-colors ${
                      active
                        ? 'border-[var(--color-accent)] bg-[var(--color-accent-bg)]'
                        : 'border-[var(--color-border)] hover:bg-[var(--color-hover)]'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold truncate">{subnet.name}</span>
                      <SubnetSourceBadge source={subnet.discovery_source ?? 'manual'} />
                    </div>
                    <div className="mt-1 flex items-center gap-2 text-xs text-[var(--color-text-secondary)]">
                      <Layers className="h-3 w-3 shrink-0" />
                      <span className="font-mono">{subnet.cidr}</span>
                    </div>
                    {gateways.length > 0 && (
                      <div className="mt-1 flex items-center gap-2 text-xs text-[var(--color-text-muted)]">
                        <Network className="h-3 w-3 shrink-0" />GW: {gateways.join(', ')}
                      </div>
                    )}
                    <div className="mt-2 flex gap-3 text-[10px]">
                      <span className="text-[var(--color-success)]">{subnet.online_count ?? 0} online</span>
                      <span className="text-[var(--color-warning)]">{subnet.stale_count ?? 0} stale</span>
                      <span className="text-[var(--color-critical)]">{subnet.offline_count ?? 0} offline</span>
                      <span className="text-[var(--color-text-muted)]">{subnet.unknown_count ?? 0} unknown</span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </Panel>

        {/* Subnet detail */}
        <div className="space-y-4">
          {selected ? (
            <>
              <Panel
                title={selected.name}
                subtitle={`${selected.cidr}${selected.description ? ` · ${selected.description}` : ''}`}
              >
                <div className="mb-4 flex justify-end">
                  {editing ? (
                    <div className="flex gap-2">
                      <button onClick={() => setEditing(false)} className="inline-flex items-center gap-1 rounded border border-[var(--color-border)] px-3 py-1.5 text-xs"><X className="h-3 w-3" />Cancel</button>
                      <button onClick={() => void handleSaveSubnet()} disabled={saving} className="inline-flex items-center gap-1 rounded bg-[var(--color-accent)] px-3 py-1.5 text-xs text-white disabled:opacity-50"><Save className="h-3 w-3" />{saving ? 'Saving…' : 'Save configuration'}</button>
                    </div>
                  ) : (
                    <button
                      onClick={() => {
                        setSubnetForm({
                          name: selected.name,
                          cidr: selected.cidr,
                          description: selected.description ?? '',
                          gateway: selected.gateway ?? '',
                        });
                        setEditing(true);
                      }}
                      className="inline-flex items-center gap-1 rounded border border-[var(--color-border)] px-3 py-1.5 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)]"
                    >
                      <Pencil className="h-3 w-3" />Edit network
                    </button>
                  )}
                </div>

                {editing && (
                  <div className="mb-4 grid gap-3 md:grid-cols-2">
                    {([
                      ['name', 'Network name'],
                      ['cidr', 'Subnet CIDR'],
                      ['description', 'Description'],
                      ['gateway', 'Known gateway'],
                    ] as const).map(([field, label]) => (
                      <label key={field} className="text-xs text-[var(--color-text-secondary)]">
                        {label}
                        <input
                          value={subnetForm[field]}
                          onChange={event => setSubnetForm(current => ({ ...current, [field]: event.target.value }))}
                          className="mt-1 w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 font-mono text-[var(--color-text)]"
                        />
                      </label>
                    ))}
                  </div>
                )}

                <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
                  {[
                    ['Hosts', selected.host_count ?? 0, Server],
                    ['Online', selected.online_count ?? 0, Wifi],
                    ['Stale', selected.stale_count ?? 0, Clock],
                    ['Offline', selected.offline_count ?? 0, Layers],
                    ['Unknown', selected.unknown_count ?? 0, CircleHelp],
                  ].map(([label, value, Icon]) => {
                    const MetricIcon = Icon as typeof Server;
                    return (
                      <div key={String(label)} className="rounded-lg border border-[var(--color-border)] p-3">
                        <div className="flex items-center gap-2 text-xs text-[var(--color-text-muted)]">
                          <MetricIcon className="h-3.5 w-3.5" />{String(label)}
                        </div>
                        <div className="mt-2 font-mono text-2xl font-semibold">{String(value)}</div>
                      </div>
                    );
                  })}
                </div>

                <dl className="mb-4 grid grid-cols-2 gap-x-6 gap-y-2 text-xs md:grid-cols-3">
                  <div><dt className="text-[var(--color-text-muted)]">CIDR</dt><dd className="font-mono">{selected.cidr}</dd></div>
                  <div><dt className="text-[var(--color-text-muted)]">Discovery</dt><dd><SubnetSourceBadge source={selected.discovery_source ?? 'manual'} /></dd></div>
                  <div><dt className="text-[var(--color-text-muted)]">Known gateway</dt><dd className="font-mono">{selected.known_gateways?.length ? selected.known_gateways.join(', ') : selected.gateway ?? 'Unknown'}</dd></div>
                  <div><dt className="text-[var(--color-text-muted)]">Last discovery</dt><dd>{formatTimestamp(selected.last_discovered_at ?? selected.discovered_at)}</dd></div>
                </dl>
                <div className="rounded border border-[var(--color-border)] p-3 text-xs">
                  <div className="font-medium">Network health</div>
                  <p className="mt-1 text-[var(--color-text-muted)]">
                    {selected.health_summary?.detail ?? 'No measured network health summary is available.'}
                  </p>
                </div>
              </Panel>

              {/* Hosts in subnet */}
              <Panel title="Hosts" subtitle="Hosts with an interface membership in this subnet">
                {!selected.hosts || selected.hosts.length === 0 ? (
                  <EmptyState title="No hosts assigned" description="Hosts will appear here when their interface reports an IP in this subnet." />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[500px] text-left text-xs">
                      <thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                        <tr><th className="px-3 py-3">HOST</th><th className="px-3 py-3">STATUS</th><th className="px-3 py-3">IP</th><th className="px-3 py-3">LAST SEEN</th></tr>
                      </thead>
                      <tbody>
                        {selected.hosts.map(host => (
                          <tr key={host.host_id} className="border-b border-[var(--color-border)]/70">
                            <td className="px-3 py-3">
                              <Link to={`/devices/${encodeURIComponent(host.host_id)}`} className="font-medium text-[var(--color-accent)] hover:underline">{host.hostname}</Link>
                              <div className="mt-0.5 font-mono text-[10px] text-[var(--color-text-muted)]">{host.host_id}</div>
                            </td>
                            <td className="px-3 py-3"><StatusBadge status={host.status} /></td>
                            <td className="px-3 py-3 font-mono">{host.last_ip ?? '—'}</td>
                            <td className="px-3 py-3 text-[var(--color-text-secondary)]">{host.last_seen ? formatTimestamp(host.last_seen) : '—'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Panel>

              {/* Interfaces */}
              {selected.interfaces && selected.interfaces.length > 0 && (
                <Panel title="Interface memberships" subtitle="Interfaces that contribute to this subnet">
                  <div className="space-y-1">
                    {selected.interfaces.map(iface => (
                      <div key={`${iface.host_id}-${iface.interface_name}-${iface.ip_address}`} className="flex items-center justify-between rounded border border-[var(--color-border)] px-3 py-2 text-xs">
                        <div>
                          <span className="font-medium">{iface.hostname ?? iface.host_id}</span>
                          <span className="mx-2 text-[var(--color-text-muted)]">·</span>
                          <span className="font-mono">{iface.interface_name}</span>
                          <span className="ml-2 text-[var(--color-text-muted)]">
                            {iface.adapter_class ?? iface.interface_type ?? 'unknown'}
                          </span>
                        </div>
                        <div className="flex items-center gap-4 text-[var(--color-text-secondary)]">
                          <span className="font-mono">{iface.ip_address}</span>
                          <span className="text-[var(--color-text-muted)]">{formatTimestamp(iface.discovered_at)}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </Panel>
              )}
            </>
          ) : (
            <Panel title="Subnet detail" subtitle="Select a subnet to inspect it.">
              <EmptyState title="No subnet selected" />
            </Panel>
          )}
        </div>
      </div>

      <div className="mt-4">
        <Panel title="Interface discovery policy" subtitle="Subnet CIDRs are calculated only from reported IPv4 prefixes or netmasks. Virtual adapters are excluded by default.">
          {interfaces.length === 0 ? (
            <EmptyState title="No interface inventory" description="Interfaces appear after an enrolled agent reports its real network configuration." />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[780px] text-left text-xs">
                <thead className="border-b border-[var(--color-border)] text-[var(--color-text-muted)]">
                  <tr><th className="px-3 py-3">HOST / INTERFACE</th><th className="px-3 py-3">CLASS</th><th className="px-3 py-3">ADDRESS / CIDR</th><th className="px-3 py-3">SUBNET ASSOCIATION</th><th className="px-3 py-3">DISCOVERY</th></tr>
                </thead>
                <tbody>
                  {interfaces.flatMap(adapter => (adapter.associations.length > 0
                    ? adapter.associations
                    : [{ ip_address: 'No IPv4 address', prefix_length: null, cidr: null, status: 'unknown' }]
                  ).map(association => {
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
                    return (
                      <tr key={`${key}-${association.ip_address}`} className="border-b border-[var(--color-border)]/70">
                        <td className="px-3 py-3">
                          <div className="font-medium">{adapter.hostname ?? adapter.host_id}</div>
                          <div className="mt-0.5 font-mono text-[var(--color-text-muted)]">{adapter.interface_name}</div>
                        </td>
                        <td className="px-3 py-3">
                          {adapter.adapter_class} · {adapter.interface_type}
                        </td>
                        <td className="px-3 py-3 font-mono">
                          {association.ip_address}{association.prefix_length !== null ? `/${association.prefix_length}` : ''}
                        </td>
                        <td className="px-3 py-3 text-[var(--color-text-secondary)]">{associationText}</td>
                        <td className="px-3 py-3">
                          <label className="inline-flex items-center gap-2">
                            <input
                              type="checkbox"
                              checked={adapter.subnet_discovery_enabled}
                              disabled={updatingPolicy === key}
                              onChange={event => void handlePolicyChange(adapter, event.target.checked)}
                            />
                            <span>{updatingPolicy === key ? 'Updating…' : adapter.subnet_discovery_enabled ? 'Included' : 'Excluded'}</span>
                          </label>
                        </td>
                      </tr>
                    );
                  }))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}

export default SubnetDashboard;
