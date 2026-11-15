import { describe, it, expect, beforeEach } from 'vitest';
import { useTimeRangeStore, useThemeStore } from './store';

// Reset stores between tests for isolation
beforeEach(() => {
  localStorage.clear();
  // Reset time range store to defaults
  const { setRange, setPreset, setLive } = useTimeRangeStore.getState();
  setRange(Date.now() - 3600000, Date.now());
  setPreset('1h', 60);
  setLive(false);
  // Reset theme store
  useThemeStore.getState().setTheme('dark', false);
});

describe('useTimeRangeStore', () => {
  it('should have default presets', () => {
    const state = useTimeRangeStore.getState();
    expect(['5m', '15m', '1h', '6h', '24h', '7d', '30d']).toContain(state.preset);
  });

  it('should support preset selection', () => {
    const { setPreset } = useTimeRangeStore.getState();
    setPreset('1h', 60);
    const state = useTimeRangeStore.getState();
    expect(state.preset).toBe('1h');
  });

  it('should support live mode toggle', () => {
    const { setLive } = useTimeRangeStore.getState();
    setLive(true);
    let state = useTimeRangeStore.getState();
    expect(state.live).toBe(true);
    setLive(false);
    state = useTimeRangeStore.getState();
    expect(state.live).toBe(false);
  });

  it('should support custom range selection', () => {
    const { setRange } = useTimeRangeStore.getState();
    setRange(1000, 2000);
    const state = useTimeRangeStore.getState();
    expect(state.from).toBe(1000);
    expect(state.to).toBe(2000);
    expect(state.preset).toBe('custom');
  });
});

describe('useThemeStore', () => {
  it('should have default dark theme', () => {
    const state = useThemeStore.getState();
    expect(state.theme).toBe('dark');
  });

  it('should support theme switching', () => {
    const { toggleTheme } = useThemeStore.getState();
    toggleTheme();
    let state = useThemeStore.getState();
    expect(state.theme).toBe('light');
    toggleTheme();
    state = useThemeStore.getState();
    expect(state.theme).toBe('dark');
  });

  it('persists an explicit user appearance preference', () => {
    useThemeStore.getState().toggleTheme();
    const stored = JSON.parse(localStorage.getItem('netpulse-theme') ?? '{}');
    expect(stored.state).toMatchObject({ theme: 'light', userPreference: true });
  });
});