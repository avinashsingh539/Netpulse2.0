import React from 'react';

interface EmptyStateProps {
  title?: string;
  description?: string;
  icon?: React.ReactNode;
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  title = 'No data available',
  description = 'There is no data to display for the selected time range.',
  icon,
}) => {
  return (
    <div className="flex flex-col items-center justify-center p-12 text-center">
      {icon && (
        <div className="mb-4 h-12 w-12 rounded-full bg-[#161D28] flex items-center justify-center text-[#6B7789]">
          {icon}
        </div>
      )}
      <h3 className="text-sm font-medium text-[#E6EAF0]">{title}</h3>
      <p className="mt-1 text-xs text-[#6B7789]">{description}</p>
    </div>
  );
};

export default EmptyState;
