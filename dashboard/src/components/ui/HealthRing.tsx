import React from 'react';

interface HealthRingProps {
  /** 0-100 health score */
  score: number;
  /** Metric color for fill */
  color?: string;
  /** Size in px */
  size?: number;
  /** Whether ring shows full or partial score */
  animate?: boolean;
}

/**
 * HealthRing - 36px ring with 0-100 health score.
 * Uses centralized health-score thresholds from master plan.
 */
export const HealthRing: React.FC<HealthRingProps> = ({
  score,
  color = '#5B8DEF',
  size = 36,
  animate = true,
}) => {
  // Health score thresholds (from master plan)
  const getRingColor = (score: number, color: string): string => {
    if (score >= 70) return color;
    if (score >= 40) return '#F5A524';
    return '#F0524F';
  };

  const ringColor = getRingColor(score, color);

  // Calculate stroke dash array
  const radius = (size - 4) / 2;
  const circumference = 2 * Math.PI * radius;
  const strokeDasharray = `${circumference}`;
  const strokeDashoffset = animate ? `${circumference - (score / 100) * circumference}` : '0';

  return (
    <div
      className="relative inline-flex"
      style={{ width: size, height: size }}
      role="img"
      aria-label={`Health score: ${score}/100`}
    >
      {/* Background ring */}
      <svg width={size} height={size} className="transform -rotate-90">
        <circle
          className="bg"
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="currentColor"
          strokeWidth="3"
        />
        {/* Foreground ring */}
        <circle
          className="fg"
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={ringColor}
          strokeWidth="3"
          strokeDasharray={strokeDasharray}
          strokeDashoffset={strokeDashoffset}
          strokeLinecap="round"
          style={{ transition: animate ? 'stroke-dashoffset 0.6s ease' : 'none' }}
        />
      </svg>
      {/* Center value */}
      <div className="absolute inset-0 flex items-center justify-center">
        <span className="text-xs font-mono font-medium tabular-nums" style={{ color: ringColor }}>
          {score}
        </span>
      </div>
    </div>
  );
};

export default HealthRing;
