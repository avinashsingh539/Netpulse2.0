import { useEffect, useState } from 'react';
import { Activity, CircleAlert, CircleCheck, Clock3 } from 'lucide-react';
import { useApplicationSettingsStore } from '../../app/store';
import { formatTime } from '../../data/format';

export function TopBar() {
  const appName = useApplicationSettingsStore(state => state.appName);
  const [apiState, setApiState] = useState<'checking' | 'connected' | 'disconnected'>('checking');
  const [checkedAt, setCheckedAt] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    const check = async () => {
      try {
        const response = await fetch('/api/v2/health', { cache: 'no-store' });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        if (active) { setApiState('connected'); setCheckedAt(Date.now()); }
      } catch {
        if (active) { setApiState('disconnected'); setCheckedAt(Date.now()); }
      }
    };
    void check();
    const timer = window.setInterval(() => void check(), 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  const Icon = apiState === 'connected' ? CircleCheck : apiState === 'disconnected' ? CircleAlert : Activity;
  const label = apiState === 'connected' ? 'API connected' : apiState === 'disconnected' ? 'API unavailable' : 'Checking API';
  const tone = apiState === 'connected' ? 'text-[var(--color-success)]' : apiState === 'disconnected' ? 'text-[var(--color-critical)]' : 'text-[var(--color-text-muted)]';

  return <header className="flex h-14 shrink-0 items-center justify-between border-b border-[var(--color-border)] bg-[var(--color-surface)] px-4 md:px-6">
    <div className="flex items-center gap-2 text-xs text-[var(--color-text-secondary)]"><span className="font-semibold text-[var(--color-text)]">{appName} 2.0</span><span className="text-[var(--color-text-muted)]">/</span><span>Infrastructure control room</span></div>
    <div className="flex items-center gap-3 text-[10px]">
      <span className={`inline-flex items-center gap-1.5 ${tone}`}><Icon className="h-3.5 w-3.5" />{label}</span>
      {checkedAt && <span className="hidden items-center gap-1 text-[var(--color-text-muted)] sm:inline-flex"><Clock3 className="h-3 w-3" />{formatTime(checkedAt)}</span>}
    </div>
  </header>;
}

export default TopBar;
