import React from 'react';

interface KPICardProps {
  value: {
    label: string;
    value: string;
    unit?: string;
    color?: string;
    trend?: 'up' | 'down' | 'neutral';
    trendValue?: number;
    sparklineData?: number[];
  };
  height?: number;
  loading?: boolean;
}

const KPICard: React.FC<KPICardProps> = ({ value, height = 112, loading }) => {
  return (
    <div className={`panel bg-[#111720] border border-[#232C3A] rounded-lg p-4 ${loading ? 'animate-pulse' : ''}`} style={{ height }}>
      <div className="flex items-start justify-between">
        <span className="text-xs text-[#9AA6B8] uppercase tracking-wider">{value.label}</span>
        <span className="text-xs text-[#6B7789]">?</span>
      </div>
      <div className="flex items-end justify-between mt-2">
        <span className="text-2xl font-mono tabular-nums text-[#E6EAF0]">{value.value}</span>
        <span className="text-xs text-[#6B7789]">{value.unit || ''}</span>
      </div>
      {value.sparklineData && value.sparklineData.length > 0 && (
        <div className="mt-2 h-6 w-full flex items-end gap-0.5">
          {value.sparklineData.map((v, i) => (
            <div key={i} className="flex-1 bg-[#5B8DEF]/20 rounded-sm" style={{ height: `${Math.max(v / 100 * 100, 20)}%` }} />
          ))}
        </div>
      )}
    </div>
  );
};

export default KPICard;
