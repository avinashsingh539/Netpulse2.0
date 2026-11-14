import React from 'react';

interface LoadingStateProps {
  width?: number;
  height?: number;
  label?: string;
}

export const LoadingState: React.FC<LoadingStateProps> = ({
  width,
  height,
  label = 'Loading...',
}) => {
  return (
    <div
      className="flex flex-col items-center justify-center p-8 text-center"
      style={{ width, height }}
    >
      <div className="animate-pulse flex h-12 w-12 rounded-full bg-[#161D28]" />
      <span className="mt-4 text-xs text-[#6B7789]">{label}</span>
    </div>
  );
};

export default LoadingState;
