import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import NetworkHealth from './NetworkHealth';

const api = vi.hoisted(() => ({
  listHosts: vi.fn(),
  listSubnets: vi.fn(),
  listSubnetInterfaces: vi.fn(),
  getNetworkHealth: vi.fn(),
}));

vi.mock('../data/api/client', () => ({ liveDataSource: api }));

const networkResponse = {
  window_from: 1,
  window_to: 2,
  interfaces: [{
    host_id: 'host-1',
    hostname: 'workstation',
    host_status: 'online',
    interface_name: 'Wi-Fi',
    interface_type: 'wifi',
    adapter_class: 'physical',
    ip_addresses: ['10.61.1.63'],
    associations: [{
      ip_address: '10.61.1.63',
      prefix_length: 24,
      cidr: '10.61.1.0/24',
      status: 'associated',
      subnet_id: 'subnet-1',
      name: 'Office Wi-Fi',
    }],
    updated_at: 2,
    measurements: {
      'net.interface_up': { value: 1, unit: 'boolean', timestamp: 2, dimensions: { interface: 'Wi-Fi' } },
      'net.rx': { value: 1250, unit: 'bytes_per_second', timestamp: 2, dimensions: { interface: 'Wi-Fi' } },
      'net.tx': { value: 725, unit: 'bytes_per_second', timestamp: 2, dimensions: { interface: 'Wi-Fi' } },
      'probe.gateway': { value: 0, unit: 'boolean', timestamp: 2, dimensions: { target: '10.61.1.1' } },
      'probe.latency': { value: 8.5, unit: 'milliseconds', timestamp: 2, dimensions: { target: '10.61.1.1' } },
      'probe.jitter': { value: 1.25, unit: 'milliseconds', timestamp: 2, dimensions: { target: '10.61.1.1' } },
      'probe.loss': { value: 25, unit: 'percent', timestamp: 2, dimensions: { target: '10.61.1.1' } },
    },
  }],
  host_probes: [{
    host_id: 'host-1',
    hostname: 'workstation',
    measurements: {
      'probe.dns': { value: 1, unit: 'boolean', timestamp: 2, dimensions: { target: 'example.com' } },
      'internet.check': { value: 1, unit: 'boolean', timestamp: 2, dimensions: { target: '1.1.1.1:443' } },
    },
  }],
};

describe('NetworkHealth', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listHosts.mockResolvedValue([{ host_id: 'host-1', hostname: 'workstation' }]);
    api.listSubnets.mockResolvedValue([{ id: 'subnet-1', name: 'Office Wi-Fi', cidr: '10.61.1.0/24' }]);
    api.listSubnetInterfaces.mockResolvedValue([{
      host_id: 'host-1',
      hostname: 'workstation',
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
        subnet_id: 'subnet-1',
        name: 'Office Wi-Fi',
      }],
      updated_at: 2,
    }]);
    api.getNetworkHealth.mockResolvedValue(networkResponse);
  });

  it('displays agent measurements and does not mislabel a failed ICMP probe as a network outage', async () => {
    render(<NetworkHealth />);

    expect(await screen.findByText('10.61.1.63/24')).toBeInTheDocument();
    expect(screen.getByText(/1,?250\.0 B\/s/)).toBeInTheDocument();
    expect(screen.getByText('1.25 ms')).toBeInTheDocument();
    expect(screen.getByText('10.61.1.1')).toBeInTheDocument();
    expect(screen.getByText('DNS uses the configured system resolver through getaddrinfo; Internet connectivity is tested with a TCP connection to the configured endpoint.')).toBeInTheDocument();
    expect(screen.getByText(/ICMP replies can be filtered/)).toBeInTheDocument();
  });

  it('passes host, interface, subnet and selected time range to the network API', async () => {
    render(<NetworkHealth />);

    await screen.findByText('10.61.1.63/24');
    fireEvent.change(screen.getByLabelText('Filter by host'), { target: { value: 'host-1' } });
    await waitFor(() => expect(screen.getByLabelText('Filter by interface')).not.toBeDisabled());
    fireEvent.change(screen.getByLabelText('Filter by subnet'), { target: { value: 'subnet-1' } });
    await screen.findByRole('option', { name: 'Wi-Fi' });
    fireEvent.change(screen.getByLabelText('Filter by interface'), { target: { value: 'Wi-Fi' } });
    expect(screen.getByLabelText('Filter by interface')).toHaveValue('Wi-Fi');
    await waitFor(() => {
      expect(api.getNetworkHealth).toHaveBeenLastCalledWith(expect.objectContaining({
        host_id: 'host-1',
        interface_name: 'Wi-Fi',
        subnet_id: 'subnet-1',
      }));
    });
    fireEvent.change(screen.getByLabelText('Filter by time range'), { target: { value: '24' } });

    await waitFor(() => {
      expect(api.getNetworkHealth).toHaveBeenLastCalledWith(expect.objectContaining({
        host_id: 'host-1',
        interface_name: 'Wi-Fi',
        subnet_id: 'subnet-1',
        from: expect.any(Number),
        to: expect.any(Number),
      }));
    });
  });
});
