import { scoreColor } from '../router.js'

export function ScoreRing({ value }) {
  const radius = 82
  const circumference = 2 * Math.PI * radius
  const clamped = Math.max(0, Math.min(100, value ?? 0))
  const offset = circumference * (1 - clamped / 100)
  const color = scoreColor(value)

  return (
    <div className="ring-wrap">
      <div className="ring">
        <svg viewBox="0 0 200 200" width="190" height="190">
          <circle cx="100" cy="100" r={radius} fill="none" stroke="#eef1f5" strokeWidth="13" />
          <circle
            cx="100"
            cy="100"
            r={radius}
            fill="none"
            stroke={color}
            strokeWidth="13"
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={offset}
            transform="rotate(-90 100 100)"
            style={{ transition: 'stroke-dashoffset .9s cubic-bezier(.4,0,.2,1)' }}
          />
        </svg>
        <div className="ring__value">
          <div>
            <div className="ring__num" style={{ color }}>
              {value === null || value === undefined ? '—' : Math.round(value)}
            </div>
            <div className="ring__unit">/ 100</div>
          </div>
        </div>
      </div>
      <div className="ring__caption">接入就绪度</div>
    </div>
  )
}

export function Counts({ summary = {} }) {
  const items = [
    ['P0', '阻塞', summary.P0 || 0],
    ['P1', '重要', summary.P1 || 0],
    ['P2', '次要', summary.P2 || 0],
    ['INFO', '提示', summary.INFO || 0],
  ]
  return (
    <div className="counts">
      {items.map(([key, label, value]) => (
        <div key={key} className={`count count--${key.toLowerCase()}`}>
          <b>{value}</b>
          <span>{label}</span>
        </div>
      ))}
    </div>
  )
}

export function DimensionBars({ dimensions }) {
  return (
    <div className="dims">
      {dimensions.map((dim) => {
        const value = dim.score
        const color = scoreColor(value)
        return (
          <div key={dim.key} style={{ display: 'contents' }}>
            <div className="dim">
              <span className="dim__name">{dim.label}</span>
              <span className="dim__track">
                <span
                  className="dim__fill"
                  style={{ width: `${value ?? 0}%`, background: color }}
                />
              </span>
              <span className="dim__score" style={{ color }}>
                {value === null ? '—' : value}
              </span>
            </div>
            <div className="dim__meta">
              通过 {dim.passed}/{dim.applicable} 项 · 权重 {dim.weight}
              {value === null && ' · 本维度不适用'}
              {dim.confidence < 0.6 && value !== null && ' · 证据偏少'}
            </div>
          </div>
        )
      })}
    </div>
  )
}