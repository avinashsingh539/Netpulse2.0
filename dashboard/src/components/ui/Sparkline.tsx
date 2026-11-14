import React from 'react';

interface SparklineProps {
  data: number[];
  color?: string;
  width?: number;
  height?: number;
}

const Sparkline: React.FC<SparklineProps> = ({
  data,
  color = '#5B8DEF',
  width = 100,
  height = 32,
}) => {
  if (!data || data.length < 2) {
    return (
      <svg width={width} height={height} className="overflow-visible">
        <line
          x1="0"
          y1={height / 2}
          x2={width}
          y2={height / 2}
          stroke={color}
          strokeWidth="1.5"
          strokeDasharray="4,2"
        />
      </svg>
    );
  }

  const min = Math.min(...data);
  const max = Math.max(...data);
  const range = max - min || 1;
  const padding = 2;

  const points = data.map((value, index) => {
    const x = (index / (data.length - 1)) * (width - padding * 2);
    const y = height - padding - ((value - min) / range) * (height - padding * 2);
    return { x, y };
  });

  const linePath = `M ${points.map((p) => `${p.x},${p.y}`).join(' L ')}`;

  return (
    <svg
      width={width}
      height={height}
      className="overflow-visible"
      aria-hidden="true"
      style={{ cursor: 'pointer' }}
    >
      <line
        x1="0"
        y1={height / 2}
        x2={width}
        y2={height / 2}
        stroke={color}
        strokeWidth="1"
        strokeDasharray="3,3"
        opacity="0.3"
      />
      <path
        d={linePath}
        fill="none"
        stroke={color}
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d={`M 0 ${height - padding} ${linePath} L ${width} ${height - padding} Z`}
        fill={color}
        opacity="0.1"
      />
    </svg>
  );
};

export default Sparkline;
