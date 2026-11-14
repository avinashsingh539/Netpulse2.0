import React from 'react';

interface StatusPillProps {
  status: 'online' | 'stale' | 'offline' | 'unknown';
  size?: 'sm' | 'md' | 'lg';
  showDot?: boolean;
}

const STATUS_CONFIG = {
  online: {
    label: 'Online',
    text: 'text-green-400',
    bg: 'bg-green-500/20',
    dot: 'bg-green-400',
    ring: 'ring-green-400',
  },
  stale: {
    label: 'Stale',
    text: 'text-amber-400',
    bg: 'bg-amber-500/20',
    dot: 'bg-amber-400',
    ring: 'ring-amber-400',
  },
  offline: {
    label: 'Offline',
    text: 'text-red-400',
    bg: 'bg-red-500/20',
    dot: 'bg-red-400',
    ring: 'ring-red-400',
  },
  unknown: {
    label: 'Unknown',
    text: 'text-slate-400',
    bg: 'bg-slate-500/20',
    dot: 'bg-slate-400',
    ring: 'ring-slate-400',
  },
};

export const StatusPill: React.FC<StatusPillProps> = ({
  status,
  size = 'sm',
  showDot = true,
}) => {
  const config = STATUS_CONFIG[status];
  const sizeClasses = {
    sm: 'text-xs px-2 py-0.5',
    md: 'text-sm px-3 py-1',
    lg: 'text-base px-4 py-1.5',
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 ${config.text} ${config.bg} ${sizeClasses[size]} rounded-full font-mono`}
      role="status"
      aria-label={`Host status: ${config.label}`}
    >
      {showDot && (
        <span className={`w-1.5 h-1.5 rounded-full ${config.dot}`} />
      )}
      {config.label}
    </span>
  );
};

export default StatusPill;
