import type { Meta, StoryObj } from '@storybook/react';
import { StatusPill } from '../../components/ui/StatusPill';

const meta: Meta<typeof StatusPill> = {
  title: 'UI/StatusPill',
  component: StatusPill,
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
    status: {
      control: 'select',
      options: ['online', 'stale', 'offline', 'unknown'],
    },
  },
};

export default meta;
type Story = StoryObj<typeof StatusPill>;

export const Online: Story = {
  args: { status: 'online' },
};

export const Stale: Story = {
  args: { status: 'stale' },
};

export const Offline: Story = {
  args: { status: 'offline' },
};

export const Unknown: Story = {
  args: { status: 'unknown' },
};

export const WithDot: Story = {
  args: { status: 'unknown', showDot: true },
};

export const DarkTheme: Story = {
  args: { status: 'online' },
  parameters: {
    backgrounds: { default: 'dark' },
  },
};

export const LightTheme: Story = {
  args: { status: 'online' },
  parameters: {
    backgrounds: { default: 'light' },
  },
};

