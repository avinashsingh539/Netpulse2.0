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
export declare const useApplicationSettingsStore: import("zustand").UseBoundStore<import("zustand").StoreApi<ApplicationSettingsState>>;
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
export declare const TIME_RANGE_PRESETS: Record<string, TimeRangePreset>;
export declare const useThemeStore: import("zustand").UseBoundStore<Omit<import("zustand").StoreApi<ThemeState>, "persist" | "setState"> & {
    setState(partial: Partial<ThemeState> | ThemeState | ((state: ThemeState) => Partial<ThemeState> | ThemeState), replace?: false | undefined): unknown;
    setState(state: ThemeState | ((state: ThemeState) => ThemeState), replace: true): unknown;
    persist: {
        setOptions: (options: Partial<import("zustand/middleware").PersistOptions<ThemeState, unknown, unknown>>) => void;
        clearStorage: () => void;
        rehydrate: () => Promise<void>;
        hasHydrated: () => boolean;
        onHydrate: (fn: (state: ThemeState) => void) => () => void;
        onFinishHydration: (fn: (state: ThemeState) => void) => () => void;
        getOptions: () => Partial<import("zustand/middleware").PersistOptions<ThemeState, unknown, unknown>>;
    };
}>;
export declare const useTimeRangeStore: import("zustand").UseBoundStore<import("zustand").StoreApi<TimeRangeState>>;
export declare const useStore: import("zustand").UseBoundStore<Omit<import("zustand").StoreApi<StoreState>, "persist" | "setState"> & {
    setState(partial: Partial<StoreState> | StoreState | ((state: StoreState) => Partial<StoreState> | StoreState), replace?: false | undefined): unknown;
    setState(state: StoreState | ((state: StoreState) => StoreState), replace: true): unknown;
    persist: {
        setOptions: (options: Partial<import("zustand/middleware").PersistOptions<StoreState, unknown, unknown>>) => void;
        clearStorage: () => void;
        rehydrate: () => Promise<void>;
        hasHydrated: () => boolean;
        onHydrate: (fn: (state: StoreState) => void) => () => void;
        onFinishHydration: (fn: (state: StoreState) => void) => () => void;
        getOptions: () => Partial<import("zustand/middleware").PersistOptions<StoreState, unknown, unknown>>;
    };
}>;
