import React from 'react';

interface ErrorStateProps {
  title?: string;
  description?: string;
  onRetry?: () => void;
}

export const ErrorState: React.FC<ErrorStateProps> = ({
  title = 'Error loading data',
  description = 'Unable to retrieve data. Please try again.',
  onRetry,
}) => {
  return (
    <div className="flex flex-col items-center justify-center p-12 text-center">
      <div className="mb-4 h-12 w-12 rounded-full bg-[#161D28] flex items-center justify-center text-[#F0524F]">
        <span>!</span>
      </div>
      <h3 className="text-sm font-medium text-[#E6EAF0]">{title}</h3>
      <p className="mt-1 text-xs text-[#6B7789]">{description}</p>
      {onRetry && (
        <button
          key="retry"
          onClick={onRetry}
          className="mt-4 px-4 py-1.5 rounded-md text-xs font-medium bg-[#161D28] border border-[#F0524F]/30 text-[#F0524F] hover:bg-[#F0524F]/10 transition-colors"
        >
          Retry
        </button>
      )}
    </div>
  );
};

export default ErrorState;
