import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import '@testing-library/jest-dom';
import { StatusPill } from '../../components/ui/StatusPill';

describe('StatusPill', () => {
  it('renders online status correctly', () => {
    render(<StatusPill status="online" />);
    const pill = screen.getByText('Online');
    expect(pill).toBeInTheDocument();
  });

  it('renders offline status correctly', () => {
    render(<StatusPill status="offline" />);
    const pill = screen.getByText('Offline');
    expect(pill).toBeInTheDocument();
  });

  it('renders stale status correctly', () => {
    render(<StatusPill status="stale" />);
    const pill = screen.getByText('Stale');
    expect(pill).toBeInTheDocument();
  });

  it('renders unknown status correctly', () => {
    render(<StatusPill status="unknown" />);
    const pill = screen.getByText('Unknown');
    expect(pill).toBeInTheDocument();
  });
});
