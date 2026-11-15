import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';

export interface ThemeState {
  theme: 'dark' | 'light';
  userPreference: boolean;
  toggleTheme: () => void;
  setTheme: (theme: 'dark' | 'light', userPreference?: boolean) => void;
}

export interface ApplicationSettingsState {
  appName: string;
  setAppName: (name: string) => void;
}

export const useApplicationSettingsStore = create<ApplicationSettingsState>((set) => ({
  appName: 'NetPulse',
  setAppName: (appName) => set({ appName }),
}));

export interface TimeRangePreset {
  label: string;
  minutes: number;
}

export interface TimeRangeState {
  from: number;
  to: number;
  live: boolean;
  preset: string;
  setRange: (from: number, to: number) => void;
  setPreset: (preset: string, minutes: number) => void;
  setLive: (live: boolean) => void;
}

export interface StoreState extends ThemeState, TimeRangeState {
  isLive: boolean;
  setIsLive: (live: boolean) => void;
  setRange: (from: number, to: number) => void;
  setPreset: (preset: string, minutes: number) => void;
  setLive: (live: boolean) => void;
}

export const TIME_RANGE_PRESETS: Record<string, TimeRangePreset> = {
  '5m': { label: 'Last 5 minutes', minutes: 5 },
  '15m': { label: 'Last 15 minutes', minutes: 15 },
  '1h': { label: 'Last hour', minutes: 60 },
  '6h': { label: 'Last 6 hours', minutes: 360 },
  '24h': { label: 'Last 24 hours', minutes: 1440 },
  '7d': { label: 'Last 7 days', minutes: 10080 },
  '30d': { label: 'Last 30 days', minutes: 43200 },
};

const now = Date.now();

export const useThemeStore = create<ThemeState>()(
  persist(
    (set) => ({
      theme: 'dark',
      userPreference: false,
      toggleTheme: () => set((state) => ({
        theme: state.theme === 'dark' ? 'light' : 'dark',
        userPreference: true,
      })),
      setTheme: (theme, userPreference = false) => set({ theme, userPreference }),
    }),
    { name: 'netpulse-theme', storage: createJSONStorage(() => localStorage) }
  )
);

export const useTimeRangeStore = create<TimeRangeState>((set) => ({
  from: now - 3600000,
  to: now,
  live: false,
  preset: '1h',
  setRange: (from, to) => set({ from, to, live: false, preset: 'custom' }),
  setPreset: (preset, minutes) =>
    set({
      from: now - minutes * 60 * 1000,
      to: now,
      live: false,
      preset,
    }),
  setLive: (live) => set({ live, preset: live ? 'live' : '1h' }),
}));

export const useStore = create<StoreState>()(
  persist(
    (set) => ({
      theme: 'dark',
      userPreference: false,
      toggleTheme: () => set((state) => ({
        theme: state.theme === 'dark' ? 'light' : 'dark',
        userPreference: true,
      })),
      setTheme: (theme, userPreference = false) => set({ theme, userPreference }),
      from: now - 3600000,
      to: now,
      live: false,
      preset: '1h',
      isLive: false,
      setIsLive: (live) => set({ isLive: live, live }),
      setRange: (from, to) => set({ from, to, live: false, preset: 'custom' }),
      setPreset: (preset, minutes) =>
        set({
          from: now - minutes * 60 * 1000,
          to: now,
          live: false,
          preset,
        }),
      setLive: (live) => set({ live, isLive: live, preset: live ? 'live' : '1h' }),
    }),
    { name: 'netpulse-store', storage: createJSONStorage(() => localStorage) }
  )
);
