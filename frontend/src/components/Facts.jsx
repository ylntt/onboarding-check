import { useMemo, useState } from 'react'
import { CATEGORY_LABEL, SEVERITY_LABEL, SEVERITY_ORDER } from '../router.js'

const CATEGORY_TABS = [
  ['all', '全部'],
  ['secrets', '密钥'],
  ['docs', '文档'],
  ['deps', '依赖'],
  ['run', '启动'],
  ['windows', '跨平台'],
  ['paths', '路径'],
]

export default function Facts({ facts, summary }) {
  const [severity, setSeverity] = useState('all')
  const [category, setCategory] = useState('all')
  const [openId, setOpenId] = useState(null)

  const filtered = useMemo(() => {
    return facts.filter(
      (f) =>
        (severity === 'all' || f.severity === severity) &&
        (category === 'all' || f.category === category),
    )
  }, [facts, severity, category])

  return (
    <>
      <div className="section-title">
        风险清单 <span>共 {facts.length} 条，按严重度排序</span>
      </div>

      <div className="filters">
        <button
          className={`filter ${severity === 'all' ? 'filter--active' : ''}`}
          onClick={() => setSeverity('all')}
        >
          全部
        </button>
        {SEVERITY_ORDER.map((key) => (
          <button
            key={key}
            className={`filter ${severity === key ? 'filter--active' : ''}`}
            onClick={() => setSeverity(key)}
          >
            {key} {SEVERITY_LABEL[key]} · {summary[key] || 0}
          </button>
        ))}
      </div>

      <div className="filters">
        {CATEGORY_TABS.map(([key, label]) => (
          <button
            key={key}
            className={`filter ${category === key ? 'filter--active' : ''}`}
            onClick={() => setCategory(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {filtered.length === 0 ? (
        <div className="empty">这一筛选下没有条目。</div>
      ) : (
        <div className="facts">
          {filtered.map((fact) => {
            const open = openId === fact.id
            return (
              <article
                key={fact.id}
                className={`fact ${open ? 'fact--open' : ''}`}
                onClick={() => setOpenId(open ? null : fact.id)}
              >
                <span className={`sev sev--${fact.severity}`}>{fact.severity}</span>
                <div className="fact__body">
                  <div className="fact__head">
                    <span className="fact__title">{fact.title}</span>
                    <span className="fact__rule">{fact.rule_id}</span>
                    {fact.gate && <span className="chip chip--off">阻塞项</span>}
                    {fact.file && (
                      <span className="fact__loc">
                        {fact.file}
                        {fact.line ? `:${fact.line}` : ''}
                      </span>
                    )}
                  </div>
                  {fact.snippet && <div className="fact__snippet">{fact.snippet}</div>}
                  {open && (
                    <dl className="fact__detail">
                      <div>
                        <dt>影响</dt>
                        <dd>{fact.impact || '—'}</dd>
                      </div>
                      <div>
                        <dt>建议</dt>
                        <dd>{fact.fix || '—'}</dd>
                      </div>
                      <div>
                        <dt>证据定位</dt>
                        <dd className="mono">
                          {fact.id} · 置信度 {fact.confidence}
                        </dd>
                      </div>
                      <div>
                        <dt>分类</dt>
                        <dd>{CATEGORY_LABEL[fact.category] || fact.category}</dd>
                      </div>
                    </dl>
                  )}
                </div>
              </article>
            )
          })}
        </div>
      )}
    </>
  )
}