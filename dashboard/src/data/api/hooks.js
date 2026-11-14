// TanStack Query hooks for NetPulse 2.0 data fetching.
// Wraps the DataSource interface with React Query for caching and reactivity.
import { useQuery, useQueryClient, useMutation } from '@tanstack/react-query';
import { liveDataSource } from './client';
// Query keys
export const QUERY_KEYS = {
    health: ['health'],
    fleetSummary: ['fleet', 'summary'],
    subnets: ['subnets'],
    subnet: (id) => ['subnets', id],
    hosts: ['hosts'],
    host: (id) => ['hosts', id],
    hostMetrics: (hostId, metricId) => ['hosts', hostId, 'metrics', metricId || 'all'],
    alerts: ['alerts'],
    incidents: ['incidents'],
};
// Get the data source (live V2 API)
export function getDataSource() {
    return liveDataSource;
}
// ---- Fleet Summary ----
export function useFleetSummary() {
    return useQuery({
        queryKey: QUERY_KEYS.fleetSummary,
        queryFn: async () => {
            const ds = getDataSource();
            return ds.fleetSummary();
        },
        refetchInterval: 5000,
        refetchIntervalInBackground: true,
    });
}
// ---- Subnets ----
export function useSubnets() {
    return useQuery({
        queryKey: QUERY_KEYS.subnets,
        queryFn: async () => {
            const ds = getDataSource();
            return ds.listSubnets();
        },
        refetchInterval: 10000,
    });
}
export function useSubnet(id) {
    return useQuery({
        queryKey: QUERY_KEYS.subnet(id),
        queryFn: async () => {
            const ds = getDataSource();
            return ds.getSubnet(id);
        },
        enabled: !!id,
    });
}
export function useCreateSubnet() {
    const client = useQueryClient();
    return useMutation({
        mutationFn: async (subnet) => {
            const ds = getDataSource();
            return ds.createSubnet(subnet);
        },
        onSuccess: () => {
            client.invalidateQueries({ queryKey: QUERY_KEYS.subnets });
        },
    });
}
// ---- Hosts ----
export function useHosts() {
    return useQuery({
        queryKey: QUERY_KEYS.hosts,
        queryFn: async () => {
            const ds = getDataSource();
            return ds.listHosts();
        },
        refetchInterval: 5000,
        refetchIntervalInBackground: true,
    });
}
export function useHost(id) {
    return useQuery({
        queryKey: QUERY_KEYS.host(id),
        queryFn: async () => {
            const ds = getDataSource();
            return ds.getHost(id);
        },
        enabled: !!id,
    });
}
export function useCreateHost() {
    const client = useQueryClient();
    return useMutation({
        mutationFn: async (host) => {
            const ds = getDataSource();
            return ds.createHost(host);
        },
        onSuccess: () => {
            client.invalidateQueries({ queryKey: QUERY_KEYS.hosts });
            client.invalidateQueries({ queryKey: QUERY_KEYS.fleetSummary });
        },
    });
}
export function useUpdateHost() {
    const client = useQueryClient();
    return useMutation({
        mutationFn: async ({ id, updates }) => {
            const ds = getDataSource();
            return ds.updateHost(id, updates);
        },
        onSuccess: (_, { id }) => {
            client.invalidateQueries({ queryKey: QUERY_KEYS.host(id) });
            client.invalidateQueries({ queryKey: QUERY_KEYS.hosts });
            client.invalidateQueries({ queryKey: QUERY_KEYS.fleetSummary });
        },
    });
}
// ---- Metrics ----
export function useHostMetrics(hostId, metricId) {
    return useQuery({
        queryKey: QUERY_KEYS.hostMetrics(hostId, metricId),
        queryFn: async () => {
            const ds = getDataSource();
            return ds.getHostMetrics(hostId, metricId);
        },
        refetchInterval: 5000,
        refetchIntervalInBackground: true,
        enabled: !!hostId,
    });
}
export function useIngestMetrics() {
    const client = useQueryClient();
    return useMutation({
        mutationFn: async ({ hostId, points }) => {
            const ds = getDataSource();
            return ds.ingestMetrics(hostId, points);
        },
        onSuccess: (_, { hostId }) => {
            client.invalidateQueries({ queryKey: QUERY_KEYS.host(hostId) });
            client.invalidateQueries({ queryKey: QUERY_KEYS.hostMetrics(hostId) });
        },
    });
}
// ---- Alerts ----
export function useAlerts() {
    return useQuery({
        queryKey: QUERY_KEYS.alerts,
        queryFn: async () => {
            const ds = getDataSource();
            return ds.listAlerts();
        },
        refetchInterval: 10000,
    });
}
// ---- Incidents ----
export function useIncidents() {
    return useQuery({
        queryKey: QUERY_KEYS.incidents,
        queryFn: async () => {
            const ds = getDataSource();
            return ds.listIncidents();
        },
        refetchInterval: 10000,
    });
}
