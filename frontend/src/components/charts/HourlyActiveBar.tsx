interface HourlyStat {
  hour: number;
  unique_users: number;
}

export function HourlyActiveBar({ data }: { data: HourlyStat[] }) {
  const maxVal = Math.max(...data.map(d => d.unique_users), 1);
  const barW = 18, gap = 3, padL = 32, padB = 28, padT = 10, chartH = 100;
  const totalW = padL + 24 * (barW + gap);
  const totalH = chartH + padB + padT;

  const yTicks = [...new Set([0, Math.ceil(maxVal / 2), maxVal])];

  return (
    <svg width={totalW} height={totalH} className="hourly-bar-chart">
      {yTicks.map(v => {
        const y = padT + chartH - (v / maxVal) * chartH;
        return (
          <g key={v}>
            <text x={padL - 4} y={y + 4} textAnchor="end" className="bar-axis-label">{v}</text>
            <line x1={padL} y1={y} x2={totalW} y2={y} className="bar-grid-line" />
          </g>
        );
      })}
      {data.map(({ hour, unique_users }) => {
        const barH = (unique_users / maxVal) * chartH;
        const x = padL + hour * (barW + gap);
        const y = padT + chartH - barH;
        return (
          <g key={hour}>
            <rect x={x} y={y} width={barW} height={barH} className="bar-rect" />
            {hour % 6 === 0 && (
              <text x={x + barW / 2} y={totalH - 4} textAnchor="middle" className="bar-axis-label">
                {hour.toString().padStart(2, '0')}h
              </text>
            )}
          </g>
        );
      })}
      <line x1={padL} y1={padT + chartH} x2={totalW} y2={padT + chartH} className="bar-baseline" />
    </svg>
  );
}
