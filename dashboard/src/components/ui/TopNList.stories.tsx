import type { Meta, StoryObj } from '@storybook/react';
import TopNList from '../../components/ui/TopNList';

const meta: Meta<typeof TopNList> = {
  title: 'UI/TopNList',
  component: TopNList,
  parameters: {
    backgrounds: {
      default: 'dark',
      values: [
        { name: 'dark', value: '#0B0F14' },
        { name: 'light', value: '#F7F8FA' },
      ],
    },
  },
  tags: ['autodocs'],
};

export default meta;
type Story = StoryObj<typeof TopNList>;

export const Default: Story = {
  args: {
    title: 'Top 5 Hosts by CPU',
    items: [
      { hostId: 'dev-001', hostname: 'web-server-01', value: 85, unit: 'percent', metricId: 'cpu.total', status: 'online' },
      { hostId: 'dev-002', hostname: 'db-node-01', value: 67, unit: 'percent', metricId: 'mem.used_pct', status: 'online' },
      { hostId: 'dev-003', hostname: 'app-server-02', value: 45, unit: 'percent', metricId: 'cpu.total', status: 'stale' },
    ],
    metricId: 'cpu.total',
    sortDesc: true,
  },
};
