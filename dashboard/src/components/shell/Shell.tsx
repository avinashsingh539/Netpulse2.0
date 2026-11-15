import { useEffect, useState } from 'react';
import {
  Activity, Bell, ChevronLeft, ChevronRight, History, LayoutDashboard,
  Monitor, Network, Settings, ShieldCheck, Wifi, Wrench, Layers,
} from 'lucide-react';
import { NavLink, Outlet } from 'react-router-dom';
import { useApplicationSettingsStore, useThemeStore } from '../../app/store';
import { TopBar } from './TopBar';
import { liveDataSource } from '../../data/api/client';
import { LogOut } from 'lucide-react';
import { configureDateDisplay, DEFAULT_DISPLAY_TIMEZONE } from '../../data/format';

const NAV_ITEMS = [
  { to: '/', icon: LayoutDashboard, label: 'Overview', end: true },
  { to: '/devices', icon: Monitor, label: 'Hosts' },
  { to: '/subnets', icon: Layers, label: 'Subnets' },
  { to: '/live', icon: Activity, label: 'Live monitoring' },
  { to: '/network', icon: Network, label: 'Network health' },
  { to: '/alerts', icon: Bell, label: 'Alerts', badge: true },
  { to: '/remote', icon: ShieldCheck, label: 'Remote management' },
  { to: '/troubleshooting', icon: Wrench, label: 'Diagnostics' },
  { to: '/events', icon: History, label: 'Events & history' },
  { to: '/settings', icon: Settings, label: 'Settings' },
];

/** Poll the alerts summary every 30 s, return active alert count. */
function useActiveAlertCount(): number {
  const [count, setCount] = useState(0);

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const summary = await liveDataSource.alertSummary();
        if (!cancelled) setCount(summary.active ?? 0);
      } catch {
        // non-fatal — keep last known count
      }
    }

    poll();
    const id = setInterval(poll, 30_000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  return count;
}

export function Shell() {
  const { theme, toggleTheme, setTheme } = useThemeStore();
  const appName = useApplicationSettingsStore(state => state.appName);
  const setAppName = useApplicationSettingsStore(state => state.setAppName);
  const [collapsed, setCollapsed] = useState(false);
  const activeAlerts = useActiveAlertCount();

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  useEffect(() => {
    let active = true;
    liveDataSource.getSettings()
      .then(settings => {
        if (!active) return;
        const general = settings.general ?? {};
        const appName = String(general.app_name?.value ?? 'NetPulse');
        const timezone = String(general.timezone?.value ?? DEFAULT_DISPLAY_TIMEZONE);
        const dateFormat = String(general.date_format?.value ?? 'YYYY-MM-DD HH:mm:ss');
        const defaultTheme = general.default_theme?.value;
        setAppName(appName);
        configureDateDisplay(timezone, dateFormat);
        if (!useThemeStore.getState().userPreference && (defaultTheme === 'dark' || defaultTheme === 'light')) {
          setTheme(defaultTheme);
        }
      })
      .catch(cause => console.error('Failed to load application display settings', cause));
    return () => { active = false; };
  }, [setAppName, setTheme]);

  return (
    <div className="app-shell flex h-screen min-h-0 overflow-hidden bg-[var(--color-bg)] text-[var(--color-text)]">
      <aside className={`z-30 flex shrink-0 flex-col border-r border-[var(--color-border)] bg-[var(--color-surface)] transition-[width] duration-200 ${collapsed ? 'w-16' : 'w-60'}`}>
        <div className="flex h-14 items-center justify-between border-b border-[var(--color-border)] px-3">
          <div className="flex min-w-0 items-center gap-2">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[var(--color-accent-bg)] text-[var(--color-accent)]"><Wifi className="h-4 w-4" /></div>
            {!collapsed && <div className="min-w-0"><div className="text-sm font-semibold tracking-tight">{appName}</div><div className="text-[10px] text-[var(--color-text-muted)]">Infrastructure observability</div></div>}
          </div>
          <button onClick={() => setCollapsed(value => !value)} aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'} className="rounded-md p-1.5 text-[var(--color-text-muted)] hover:bg-[var(--color-hover)] hover:text-[var(--color-text)]">
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>
        <nav className="flex-1 space-y-1 overflow-y-auto p-2" aria-label="Main navigation">
          {NAV_ITEMS.map(item => {
            const Icon = item.icon;
            const showBadge = item.badge && activeAlerts > 0;
            return <NavLink key={item.to} to={item.to} end={item.end} title={collapsed ? item.label : undefined}
              className={({ isActive }) => `flex items-center gap-3 rounded-md px-3 py-2.5 text-xs transition-colors ${isActive ? 'bg-[var(--color-accent-bg)] font-semibold text-[var(--color-accent)]' : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)] hover:text-[var(--color-text)]'} ${collapsed ? 'justify-center px-2' : ''}`}>
              <span className="relative shrink-0">
                <Icon className="h-4 w-4" />
                {showBadge && (
                  <span className="absolute -right-1.5 -top-1.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-red-500 px-0.5 text-[9px] font-bold leading-none text-white">
                    {activeAlerts > 99 ? '99+' : activeAlerts}
                  </span>
                )}
              </span>
              {!collapsed && <span className="flex-1">{item.label}</span>}
              {!collapsed && showBadge && (
                <span className="ml-auto flex h-4 min-w-4 items-center justify-center rounded-full bg-red-500 px-1 text-[9px] font-bold leading-none text-white">
                  {activeAlerts > 99 ? '99+' : activeAlerts}
                </span>
              )}
            </NavLink>;
          })}
        </nav>
        <div className={`border-t border-[var(--color-border)] p-2 space-y-1 ${collapsed ? 'flex flex-col items-center' : ''}`}>
          <button onClick={toggleTheme} className="flex w-full items-center gap-3 rounded-md px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)] hover:text-[var(--color-text)]" title="Toggle theme">
            <span className="w-4 text-center">{theme === 'dark' ? '☀' : '☾'}</span>{!collapsed && (theme === 'dark' ? 'Light appearance' : 'Dark appearance')}
          </button>
          <button
            onClick={() => { liveDataSource.clearSession(); window.location.reload(); }}
            className="flex w-full items-center gap-3 rounded-md px-3 py-2 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-hover)] hover:text-[var(--color-text)]"
            title="Sign out"
          >
            <LogOut className="h-4 w-4 shrink-0" />
            {!collapsed && <span>Sign out</span>}
          </button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <TopBar />
        <main className="min-h-0 flex-1 overflow-y-auto px-4 py-5 md:px-6">
          <div className="mx-auto w-full max-w-[1600px]"><Outlet /></div>
        </main>
      </div>
    </div>
  );
}

export default Shell;
