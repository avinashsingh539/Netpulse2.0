import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const api = vi.hoisted(() => ({
  listSubnets: vi.fn(),
  listSubnetInterfaces: vi.fn(),
  triggerSubnetDiscovery: vi.fn(),
  updateSubnet: vi.fn(),
  createSubnet: vi.fn(),
  updateInterfaceSubnetDiscovery: vi.fn(),
}));

vi.mock('../../data/api/client', () => ({ liveDataSource: api }));

import { SubnetDashboard } from './SubnetDashboard';

afterEach(() => {
  vi.clearAllMocks();
});

describe('SubnetDashboard', () => {
  it('shows evidence-based subnet associations and allows adapter discovery policy changes', async () => {
    api.listSubnets.mockResolvedValue([{
      id: 'auto-10-61-1-0-24',
      name: 'Auto 10.61.1.0/24',
      cidr: '10.61.1.0/24',
      description: null,
      discovery_source: 'auto',
      gateway: null,
      discovered_at: 1000,
      last_discovered_at: 2000,
      created_at: 1000,
      updated_at: 2000,
      host_count: 1,
      online_count: 1,
      stale_count: 0,
      offline_count: 0,
      interfaces: [],
      hosts: [],
      health_summary: {
        status: 'unavailable',
        measured_at: null,
        detail: 'Network health measurements have not been collected for this subnet.',
      },
    }]);
    api.listSubnetInterfaces.mockResolvedValue([
      {
        host_id: 'host-1',
        hostname: 'host-1',
        interface_name: 'Wi-Fi',
        interface_type: 'wifi',
        adapter_class: 'physical',
        is_virtual: false,
        subnet_discovery_enabled: true,
        ip_addresses: ['10.61.1.63'],
        associations: [{
          ip_address: '10.61.1.63',
          prefix_length: 24,
          cidr: '10.61.1.0/24',
          status: 'associated',
          name: 'Office',
        }],
        updated_at: 1000,
      },
      {
        host_id: 'host-1',
        hostname: 'host-1',
        interface_name: 'Ethernet 2',
        interface_type: 'virtual',
        adapter_class: 'virtual',
        is_virtual: true,
        subnet_discovery_enabled: false,
        ip_addresses: ['192.168.56.1'],
        associations: [{
          ip_address: '192.168.56.1',
          prefix_length: 24,
          cidr: '192.168.56.0/24',
          status: 'excluded',
        }],
        updated_at: 1000,
      },
      {
        host_id: 'host-1',
        hostname: 'host-1',
        interface_name: 'Unmasked',
        interface_type: 'ethernet',
        adapter_class: 'unknown',
        is_virtual: false,
        subnet_discovery_enabled: true,
        ip_addresses: ['172.20.1.5'],
        associations: [{
          ip_address: '172.20.1.5',
          prefix_length: null,
          cidr: null,
          status: 'unknown',
        }],
        updated_at: 1000,
      },
    ]);

    render(<MemoryRouter><SubnetDashboard /></MemoryRouter>);

    await waitFor(() => {
      expect(screen.getAllByText('10.61.1.0/24').length).toBeGreaterThan(0);
    });
    expect(screen.getByText('Unknown · no usable IPv4 prefix/netmask')).toBeInTheDocument();
    expect(screen.getByText(/Excluded by adapter policy/)).toBeInTheDocument();

    const adapterRow = screen.getByText('Ethernet 2').closest('tr');
    expect(adapterRow).not.toBeNull();
    fireEvent.click(within(adapterRow!).getByRole('checkbox'));

    await waitFor(() => {
      expect(api.updateInterfaceSubnetDiscovery).toHaveBeenCalledWith(
        'host-1',
        'Ethernet 2',
        true,
      );
    });
  });

  it('shows known gateways and measured subnet evidence after agent telemetry arrives', async () => {
    api.listSubnets.mockResolvedValue([{
      id: 'auto-10-61-1-0-24',
      name: 'Office Wi-Fi',
      cidr: '10.61.1.0/24',
      description: null,
      discovery_source: 'auto',
      gateway: null,
      known_gateways: ['10.61.1.1', '10.61.1.254'],
      discovered_at: 1000,
      last_discovered_at: 2000,
      created_at: 1000,
      updated_at: 2000,
      host_count: 1,
      online_count: 1,
      stale_count: 0,
      offline_count: 0,
      interfaces: [],
      hosts: [],
      health_summary: {
        status: 'measured',
        measured_at: 3000,
        detail: 'Last hour evidence — interface link up/down/not measured: 1/0/0.',
      },
    }]);
    api.listSubnetInterfaces.mockResolvedValue([]);

    render(<MemoryRouter><SubnetDashboard /></MemoryRouter>);

    expect((await screen.findAllByText(/10\.61\.1\.1, 10\.61\.1\.254/)).length).toBeGreaterThan(0);
    expect(screen.getByText('Last hour evidence — interface link up/down/not measured: 1/0/0.')).toBeInTheDocument();
  });
});
