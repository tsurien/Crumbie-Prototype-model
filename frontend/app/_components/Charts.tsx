"use client";

import { useEffect, useRef, useState } from "react";

/** 컨테이너 실제 폭에 맞춰 viewBox를 잡아 글자·마커 크기가 늘어나지 않게 한다 */
function useWidth(initial = 600) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(initial);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

type Series = { name: string; color: string; points: { x: string; y: number }[] };

/** 꺾은선 차트: 2px 선, 8px 마커, 크로스헤어 + 툴팁, 2개 이하 시리즈는 끝점 직접 라벨 */
export function LineChart({ series, unit, height = 220 }: { series: Series[]; unit: string; height?: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const [ref, W] = useWidth();
  const H = height;
  const pad = { l: 36, r: series.length > 1 ? 56 : 16, t: 16, b: 28 };
  const xs = series[0].points.map((p) => p.x);
  const all = series.flatMap((s) => s.points.map((p) => p.y));
  const min = Math.floor((Math.min(...all) - 0.3) * 2) / 2;
  const max = Math.ceil((Math.max(...all) + 0.3) * 2) / 2;
  const x = (i: number) => pad.l + (i * (W - pad.l - pad.r)) / (xs.length - 1);
  const y = (v: number) => pad.t + ((max - v) * (H - pad.t - pad.b)) / (max - min);
  const ticks = Array.from({ length: 4 }, (_, i) => min + ((max - min) * i) / 3);

  return (
    <div className="chart" ref={ref}>
      {series.length > 1 && (
        <div className="legend">
          {series.map((s) => (
            <span key={s.name}>
              <i style={{ background: s.color }} />
              {s.name}
            </span>
          ))}
        </div>
      )}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${series.map((s) => s.name).join(", ")} ${unit} 변화`} onMouseLeave={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line className="grid-line" x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} />
            <text className="axis-label" x={pad.l - 8} y={y(t) + 4} textAnchor="end">
              {t.toFixed(1)}
            </text>
          </g>
        ))}
        {xs.map((lbl, i) => (
          <text key={lbl} className="axis-label" x={x(i)} y={H - 6} textAnchor="middle">
            {lbl}
          </text>
        ))}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} stroke="var(--color-text-muted)" strokeDasharray="3 3" />}
        {series.map((s) => (
          <g key={s.name}>
            <polyline
              fill="none"
              stroke={s.color}
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
              points={s.points.map((p, i) => `${x(i)},${y(p.y)}`).join(" ")}
            />
            {s.points.map((p, i) => (
              <circle key={i} cx={x(i)} cy={y(p.y)} r={hover === i ? 5.5 : 4} fill={s.color} stroke="var(--color-surface)" strokeWidth={2} />
            ))}
            {series.length > 1 && (
              <text x={x(xs.length - 1) + 10} y={y(s.points.at(-1)!.y) + 4} fontSize="12" fontWeight="700" fill="var(--color-text)">
                {s.name}
              </text>
            )}
          </g>
        ))}
        {xs.map((_, i) => (
          <rect
            key={i}
            x={x(i) - (W - pad.l - pad.r) / (xs.length - 1) / 2}
            y={0}
            width={(W - pad.l - pad.r) / (xs.length - 1)}
            height={H}
            fill="transparent"
            onMouseEnter={() => setHover(i)}
            onTouchStart={() => setHover(i)}
          />
        ))}
      </svg>
      {hover !== null && (
        <div className="chart-tip" style={{ left: `${(x(hover) / W) * 100}%`, top: `${(Math.min(...series.map((s) => y(s.points[hover].y))) / H) * 100}%` }}>
          <b>{xs[hover]}</b>
          {series.map((s) => (
            <div key={s.name} className="num">
              {series.length > 1 ? `${s.name} ` : ""}
              {s.points[hover].y}
              {unit}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** 세로 막대: 4px 둥근 끝, 막대 사이 간격, 막대별 툴팁 */
export function ColumnChart({ data, color, unit, height = 200 }: { data: { label: string; value: number }[]; color: string; unit: string; height?: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const [ref, W] = useWidth();
  const H = height;
  const pad = { l: 28, r: 8, t: 20, b: 28 };
  const max = Math.max(0, ...data.map((d) => d.value)) + 1;
  const bw = (W - pad.l - pad.r) / data.length;
  const y = (v: number) => pad.t + ((max - v) * (H - pad.t - pad.b)) / max;
  const ticks = [0, Math.round(max / 2), max];

  return (
    <div className="chart" ref={ref}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="주별 산책 횟수" onMouseLeave={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line className="grid-line" x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} />
            <text className="axis-label" x={pad.l - 8} y={y(t) + 4} textAnchor="end">
              {t}
            </text>
          </g>
        ))}
        {data.map((d, i) => {
          const bx = pad.l + i * bw + bw * 0.25;
          const w = bw * 0.5;
          const top = y(d.value);
          const base = y(0);
          const r = Math.min(4, base - top);
          return (
            <g key={d.label} onMouseEnter={() => setHover(i)} onTouchStart={() => setHover(i)}>
              <rect x={pad.l + i * bw} y={0} width={bw} height={H} fill="transparent" />
              <path
                d={`M${bx},${base} V${top + r} Q${bx},${top} ${bx + r},${top} H${bx + w - r} Q${bx + w},${top} ${bx + w},${top + r} V${base} Z`}
                fill={color}
                opacity={hover === null || hover === i ? 1 : 0.55}
              />
              <text className="axis-label" x={bx + w / 2} y={H - 6} textAnchor="middle">
                {d.label}
              </text>
              {i === data.length - 1 && (
                <text x={bx + w / 2} y={top - 6} textAnchor="middle" fontSize="12" fontWeight="700" fill="var(--color-text)">
                  {d.value}
                  {unit}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      {hover !== null && (
        <div className="chart-tip" style={{ left: `${((pad.l + hover * bw + bw / 2) / W) * 100}%`, top: `${(y(data[hover].value) / H) * 100}%` }}>
          <b>{data[hover].label}</b> · <span className="num">{data[hover].value}{unit}</span>
        </div>
      )}
    </div>
  );
}
