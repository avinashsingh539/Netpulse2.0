import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
export const useApplicationSettingsStore = create((set) => ({
    appName: 'NetPulse',
    setAppName: (appName) => set({ appName }),
}));
export const TIME_RANGE_PRESETS = {
    '5m': { label: 'Last 5 minutes', minutes: 5 },
    '15m': { label: 'Last 15 minutes', minutes: 15 },
    '1h': { label: 'Last hour', minutes: 60 },
    '6h': { label: 'Last 6 hours', minutes: 360 },
    '24h': { label: 'Last 24 hours', minutes: 1440 },
    '7d': { label: 'Last 7 days', minutes: 10080 },
    '30d': { label: 'Last 30 days', minutes: 43200 },
};
const now = Date.now();
export const useThemeStore = create()(persist((set) => ({
    theme: 'dark',
    userPreference: false,
    toggleTheme: () => set((state) => ({
        theme: state.theme === 'dark' ? 'light' : 'dark',
        userPreference: true,
    })),
    setTheme: (theme, userPreference = false) => set({ theme, userPreference }),
}), { name: 'netpulse-theme', storage: createJSONStorage(() => localStorage) }));
export const useTimeRangeStore = create((set) => ({
    from: now - 3600000,
    to: now,
    live: false,
    preset: '1h',
    setRange: (from, to) => set({ from, to, live: false, preset: 'custom' }),
    setPreset: (preset, minutes) => set({
        from: now - minutes * 60 * 1000,
        to: now,
        live: false,
        preset,
    }),
    setLive: (live) => set({ live, preset: live ? 'live' : '1h' }),
}));
export const useStore = create()(persist((set) => ({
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
    setPreset: (preset, minutes) => set({
        from: now - minutes * 60 * 1000,
        to: now,
        live: false,
        preset,
    }),
    setLive: (live) => set({ live, isLive: live, preset: live ? 'live' : '1h' }),
}), { name: 'netpulse-store', storage: createJSONStorage(() => localStorage) }));
