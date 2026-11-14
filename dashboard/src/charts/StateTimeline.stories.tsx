import type { Meta, StoryObj } from '@storybook/react';
import StateTimeline from './StateTimeline';

const meta: Meta<typeof StateTimeline> = {
  title: 'Charts/StateTimeline',
  component: StateTimeline,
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
type Story = StoryObj<typeof StateTimeline>;

export const Default: Story = {
  args: {
    height: 200,
  },
};
