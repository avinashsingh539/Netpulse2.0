// Mock data source for NetPulse 2.0.
// Returns simulated data with the same types as the live API.
// Used for development, testing, and demos without a backend.
const now = Date.now();
const MOCK_HOSTS = [
    {
        host_id: 'NETPULSE-DEMO-PC-01',
        subnet_id: 'subnet-01',
        hostname: 'demo-pc-01',
        status: 'online',
        last_seen: now - 30000,
        last_ip: '10.242.156.63',
        first_seen: now - 3600000,
        created_at: now - 3600000,
        updated_at: now - 30000,
    },
    {
        host_id: 'PC-DEV-01',
        subnet_id: 'subnet-01',
        hostname: 'pc-dev-01',
        status: 'stale',
        last_seen: now - 300000,
        last_ip: '10.242.156.64',
        first_seen: now - 7200000,
        created_at: now - 7200000,
        updated_at: now - 300000,
    },
];
const MOCK_SUBNETS = [
    {
        id: 'subnet-01',
        name: 'Lab Subnet',
        cidr: '10.242.156.0/24',
        description: 'Primary lab network segment',
        discovery_source: 'manual',
        gateway: null,
        discovered_at: null,
        last_discovered_at: null,
        created_at: now - 86400000,
        updated_at: now - 86400000,
    },
];
const MOCK_ALERTS = [];
const MOCK_INCIDENTS = [];
export class MockDataSource {
    hosts = [...MOCK_HOSTS];
    subnets = [...MOCK_SUBNETS];
    alerts = [...MOCK_ALERTS];
    incidents = [...MOCK_INCIDENTS];
    metrics = new Map();
    async health() {
        return { status: 'ok', service: 'netpulse-v2-api-mock', version: '2.0.0' };
    }
    async fleetSummary() {
        const online = this.hosts.filter((h) => h.status === 'online').length;
        const stale = this.hosts.filter((h) => h.status === 'stale').length;
        const offline = this.hosts.filter((h) => h.status === 'offline').length;
        const unknown = this.hosts.filter((h) => h.status === 'unknown').length;
        const activeAlerts = this.alerts.filter((a) => a.status === 'active').length;
        return {
            total_hosts: this.hosts.length,
            online_hosts: online,
            stale_hosts: stale,
            offline_hosts: offline,
            unknown_hosts: unknown,
            total_alerts: this.alerts.length,
            active_alerts: activeAlerts,
        };
    }
    async listSubnets() {
        return [...this.subnets];
    }
    async getSubnet(id) {
        const subnet = this.subnets.find((s) => s.id === id);
        if (!subnet)
            throw new Error('Subnet not found');
        return { ...subnet };
    }
    async createSubnet(subnet) {
        const newSubnet = {
            ...subnet,
            description: subnet.description ?? null,
            discovery_source: 'manual',
            gateway: null,
            discovered_at: null,
            last_discovered_at: null,
            created_at: now,
            updated_at: now,
        };
        this.subnets.push(newSubnet);
        return { ...newSubnet };
    }
    async listHosts() {
        return [...this.hosts];
    }
    async getHost(id) {
        const host = this.hosts.find((h) => h.host_id === id);
        if (!host)
            throw new Error('Host not found');
        return { ...host };
    }
    async createHost(host) {
        const newHost = {
            ...host,
            status: 'unknown',
            last_seen: null,
            last_ip: null,
            first_seen: now,
            created_at: now,
            updated_at: now,
        };
        this.hosts.push(newHost);
        return { ...newHost };
    }
    async updateHost(id, updates) {
        const idx = this.hosts.findIndex((h) => h.host_id === id);
        if (idx === -1)
            throw new Error('Host not found');
        this.hosts[idx] = { ...this.hosts[idx], ...updates, updated_at: now };
        return { ...this.hosts[idx] };
    }
    async getHostMetrics(hostId, metricId, limit = 100) {
        const key = `${hostId}:${metricId || 'all'}`;
        let points = this.metrics.get(key) || [];
        if (metricId) {
            points = points.filter((p) => p.metric_id === metricId);
        }
        points = points.sort((a, b) => b.timestamp - a.timestamp).slice(0, limit);
        return { host_id: hostId, metric_id: metricId || '', points };
    }
    async ingestMetrics(hostId, points) {
        const key = `${hostId}:all`;
        const existing = this.metrics.get(key) || [];
        existing.push(...points);
        this.metrics.set(key, existing);
        // Update host last_seen
        const latestTs = Math.max(...points.map((p) => p.timestamp), now);
        const hostIdx = this.hosts.findIndex((h) => h.host_id === hostId);
        if (hostIdx !== -1) {
            this.hosts[hostIdx] = { ...this.hosts[hostIdx], last_seen: latestTs, updated_at: now };
        }
        return { accepted: true, batch_id: 'mock-batch', host_id: hostId };
    }
    async listAlerts() {
        return [...this.alerts];
    }
    async listIncidents() {
        return [...this.incidents];
    }
    async listDiagnostics(_hostId) {
        return [];
    }
    async listProbes(_hostId) {
        return [];
    }
    async listProcessSnapshots(_hostId) {
        return [];
    }
    async listPartitions(_hostId) {
        return [];
    }
    async listLogEvents(_hostId) {
        return [];
    }
}
export const mockDataSource = new MockDataSource();
