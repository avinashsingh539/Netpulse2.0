import type { Meta, StoryObj } from '@storybook/react';
import KPICard from '../../components/ui/KPICard';

const meta: Meta<typeof KPICard> = {
  title: 'UI/KPICard',
  component: KPICard,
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
  argTypes: {
    height: { control: 'number', min: 80, max: 200 },
  },
};

export default meta;
type Story = StoryObj<typeof KPICard>;

export const Loading: Story = {
  args: {
    value: {
      label: 'CPU Utilization',
      value: '42.5%',
      unit: '%',
      color: '#5B8DEF',
      sparklineData: [40, 42, 45, 41, 44, 46, 48, 47, 45, 43],
    },
    height: 112,
    loading: true,
  },
};

export const Normal: Story = {
  args: {
    value: {
      label: 'CPU Utilization',
      value: '42.5%',
      unit: '%',
      color: '#5B8DEF',
      sparklineData: [40, 42, 45, 41, 44, 46, 48, 47, 45, 43],
    },
    height: 112,
  },
};

export const ErrorState: Story = {
  args: {
    value: {
      label: 'Memory Utilization',
      value: '94.2%',
      unit: '%',
      color: '#F0524F',
      trend: 'up',
      trendValue: 12.5,
      sparklineData: [30, 35, 40, 45, 50, 55, 60, 70, 80, 90, 94],
    },
    height: 112,
  },
};

export const DarkTheme: Story = {
  args: {
    value: {
      label: 'Network Throughput',
      value: '15.2 MB/s',
      unit: 'B/s',
      color: '#38BDF8',
      sparklineData: [5000000, 8000000, 12000000, 20000000, 30000000, 25000000, 18000000, 12000000, 6000000, 3000000],
    },
    height: 112,
  },
  parameters: {
    backgrounds: { default: 'dark' },
  },
};

export const LightTheme: Story = {
  args: {
    value: {
      label: 'Memory Leak Rate',
      value: '1.4 MB/s',
      unit: 'B/s',
      color: '#F5A524',
      sparklineData: [100, 200, 350, 500, 700, 1000, 1400, 1200, 800, 400],
    },
    height: 112,
  },
  parameters: {
    backgrounds: { default: 'light' },
  },
};
