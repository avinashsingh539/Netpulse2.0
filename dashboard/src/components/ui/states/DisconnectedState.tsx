import React from 'react';

interface DisconnectedStateProps {
  title?: string;
  description?: string;
  lastData?: string | null;
}

export const DisconnectedState: React.FC<DisconnectedStateProps> = ({
  title = 'Disconnected',
  description = 'The data source is unavailable. Previously received data is preserved below.',
  lastData,
}) => {
  return (
    <div className="flex flex-col items-center justify-center p-12 text-center">
      <div className="mb-4 h-12 w-12 rounded-full bg-[#161D28] flex items-center justify-center text-[#6B7789]">
        <span>X</span>
      </div>
      <h3 className="text-sm font-medium text-[#E6EAF0]">{title}</h3>
      <p className="mt-1 text-xs text-[#6B7789]">{description}</p>
      {lastData && (
        <p className="mt-3 text-[10px] text-[#6B7789] font-mono">
          Last data: {lastData}
        </p>
      )}
    </div>
  );
};

export default DisconnectedState;
