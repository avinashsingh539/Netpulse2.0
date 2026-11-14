import type { Meta, StoryObj } from '@storybook/react';


import { HealthRing } from '../../components/ui/HealthRing';

const meta: Meta<typeof HealthRing> = {
  title: 'UI/HealthRing',
  component: HealthRing,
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
    score: { control: 'number', min: 0, max: 100, step: 5 },
    size: { control: 'number', min: 20, max: 60 },
  },
};

export default meta;
type Story = StoryObj<typeof HealthRing>;

export const Healthy: Story = {
  args: { score: 85, color: '#2FBF71' },
};

export const Warning: Story = {
  args: { score: 55, color: '#F5A524' },
};

export const Critical: Story = {
  args: { score: 25, color: '#F0524F' },
};

export const Medium: Story = {
  args: { score: 45, color: '#5B8DEF' },
};

export const Small: Story = {
  args: { score: 70, color: '#5B8DEF', size: 24 },
};

export const Large: Story = {
  args: { score: 90, color: '#2FBF71', size: 56 },
};


