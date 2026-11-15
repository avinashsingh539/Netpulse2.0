import React from 'react';
import { formatTime } from '../../../data/format';

interface StaleStateProps {
  lastUpdated?: number | null;
  title?: string;
}

export const StaleState: React.FC<StaleStateProps> = ({
  lastUpdated,
  title = 'Data is stale',
}) => {
  const lastUpdatedText = lastUpdated
    ? `Last update: ${formatTime(lastUpdated)}`
    : 'No updates received';

  return (
    <div className="flex flex-col items-center justify-center p-8 text-center">
      <div className="mb-3 h-8 w-8 rounded-full bg-[#161D28] flex items-center justify-center text-[#F5A524]">
        <span>!</span>
      </div>
      <h3 className="text-sm font-medium text-[#E6EAF0]">{title}</h3>
      <p className="mt-1 text-xs text-[#6B7789]">{lastUpdatedText}</p>
      <p className="mt-1 text-[10px] text-[#F5A524] uppercase tracking-wider">
        Stale data may not reflect the current state.
      </p>
    </div>
  );
};

export default StaleState;
