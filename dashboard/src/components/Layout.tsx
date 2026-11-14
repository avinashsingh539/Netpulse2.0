import { Outlet, NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  Monitor,
  Activity,
  HeartPulse,
  Bell,
  Wrench,
  History,
  Settings,
  Wifi,
  RefreshCw,
  AlertTriangle,
  CheckCircle,
  ServerOff,
} from 'lucide-react';

const navItems = [
  { to: '/', icon: LayoutDashboard, label: 'Overview' },
  { to: '/devices', icon: Monitor, label: 'Devices' },
  { to: '/live', icon: Activity, label: 'Live Monitoring' },
  { to: '/network', icon: HeartPulse, label: 'Network Health' },
  { to: '/alerts', icon: Bell, label: 'Alerts' },
  { to: '/troubleshooting', icon: Wrench, label: 'Troubleshooting' },
  { to: '/events', icon: History, label: 'Events & History' },
  { to: '/settings', icon: Settings, label: 'Settings' },
];

interface LayoutProps {
  staleAgents?: Record<string, string>;
  onlineAgents?: Record<string, string>;
  wsStatus?: string;
}

export default function Layout({ staleAgents = {}, onlineAgents = {}, wsStatus = 'connecting' }: LayoutProps) {
  const staleCount = Object.keys(staleAgents).length;
  const onlineCount = Object.keys(onlineAgents).length;
  const hasStale = staleCount > 0;
  const isLive = wsStatus === 'connected';
  const isError = wsStatus === 'error';

  return (
    <div className="flex h-screen bg-[#0a0f1a] text-slate-200">
      {/* Sidebar */}
      <aside className="w-64 flex-shrink-0 bg-[#111827] border-r border-slate-700 flex flex-col">
        <div className="p-6 border-b border-slate-700">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg bg-cyan-500/20 flex items-center justify-center">
              <Wifi className="w-6 h-6 text-cyan-400" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-white">NetPulse</h1>
              <p className="text-xs text-slate-400">Network Monitor</p>
            </div>
          </div>
        </div>
        <nav className="flex-1 p-4 space-y-1 overflow-y-auto">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-all ${
                  isActive
                    ? 'bg-cyan-500/20 text-cyan-400 border-l-2 border-cyan-400'
                    : 'text-slate-400 hover:bg-slate-700/50 hover:text-slate-200'
                }`
              }
            >
              <item.icon className="w-5 h-5" />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="p-4 border-t border-slate-700">
          {hasStale ? (
            <div className="flex items-center gap-2 text-xs text-red-400 bg-red-500/10 border border-red-500/20 rounded-lg p-3">
              <AlertTriangle className="w-4 h-4" />
              <span className="font-medium">{staleCount} device(s) stale</span>
              <span className="text-slate-500 ml-2">No recent report received. Does not prove the PC is powered off.</span>
            </div>
          ) : (
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <CheckCircle className="w-3 h-3 text-green-400" />
              <span>{onlineCount} online</span>
            </div>
          )}
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 overflow-auto">
        <header className="sticky top-0 z-10 bg-[#0a0f1a]/80 backdrop-blur border-b border-slate-700 px-6 py-4 flex items-center justify-between">
          <div>
            <h2 className="text-xl font-semibold text-white">NetPulse Dashboard</h2>
            <p className="text-sm text-slate-400">Real-time network monitoring</p>
          </div>
          <div className="flex items-center gap-4">
            {hasStale ? (
              <div className="flex items-center gap-2 text-sm text-red-400 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-1.5">
                <AlertTriangle className="w-4 h-4" />
                <span>{staleCount} device(s) stale</span>
              </div>
            ) : isLive ? (
              <div className="flex items-center gap-2 text-sm text-green-400">
                <span className="w-2 h-2 rounded-full bg-green-400 animate-pulse" />
                <span>Live</span>
              </div>
            ) : isError ? (
              <div className="flex items-center gap-2 text-sm text-red-400">
                <ServerOff className="w-4 h-4" />
                <span>Connection error</span>
              </div>
            ) : (
              <div className="flex items-center gap-2 text-sm text-slate-400">
                <span className="w-2 h-2 rounded-full bg-slate-400 animate-pulse" />
                <span>Connecting</span>
              </div>
            )}
            <button className="p-2 rounded-lg hover:bg-slate-700/50 text-slate-400 hover:text-slate-200 transition-colors">
              <RefreshCw className="w-5 h-5" />
            </button>
          </div>
        </header>
        <div className="p-6">
          <Outlet />
        </div>
      </main>
    </div>
  );
}