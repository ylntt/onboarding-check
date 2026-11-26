const STATUS_LABEL = {
  ok: 'AI 已参与',
  fallback: 'AI 降级（规则模板）',
  disabled: 'AI 未启用',
  invalid: 'AI 输出未通过校验',
}

export default function AiCard({ ai, facts }) {
  if (!ai) return null
  const ok = ai.status === 'ok'
  const byId = Object.fromEntries((facts || []).map((f) => [f.id, f]))
  const estimate = ai.onboarding_estimate || {}

  return (
    <section className="card ai">
      <div className="ai__head">
        <div className="card__title" style={{ margin: 0 }}>
          AI 接入建议
        </div>
        <span className={ok ? 'chip chip--ok' : 'chip chip--off'}>
          {ok ? `${STATUS_LABEL.ok} · ${ai.model || ''}` : STATUS_LABEL[ai.status] || ai.status}
        </span>
      </div>

      <p className="ai__summary">{ai.executive_summary}</p>

      <div className="ai__grid">
        <div className="estimate">
          <div className="estimate__num">
            {estimate.days_min ?? '—'}
            <small> – {estimate.days_max ?? '—'} 人天</small>
          </div>
          <div className="estimate__why">{estimate.reason || '预计接入工时'}</div>
        </div>

        <div className="plan">
          {(ai.fix_plan || []).map((day) => (
            <div key={day.day} className="plan__day">
              <span className="plan__badge">第 {day.day} 天</span>
              <ul className="plan__tasks">
                {day.tasks.map((task, index) => (
                  <li key={index}>{task}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </div>

      {ai.top_risks_ranked?.length > 0 && (
        <div style={{ marginTop: 18 }}>
          <div className="card__title">AI 认为最该先处理的</div>
          <div className="facts" style={{ gap: 6 }}>
            {ai.top_risks_ranked.map((item) => {
              const fact = byId[item.evidence_id]
              return (
                <div
                  key={item.evidence_id}
                  style={{ display: 'flex', gap: 10, alignItems: 'flex-start', fontSize: 13.5 }}
                >
                  <span className={`sev sev--${fact?.severity || 'INFO'}`}>
                    {fact?.severity || '—'}
                  </span>
                  <span style={{ color: 'var(--ink-2)' }}>
                    <b>{fact?.title || item.evidence_id}</b>：{item.why_it_matters}
                  </span>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {ai.blocked_claims?.length > 0 && (
        <div className="ai__blocked">
          ⚠️ 已拦截 {ai.blocked_claims.length} 条无证据支撑的 AI 结论（引用的证据在本次扫描结果中不存在）。
        </div>
      )}

      {ai.disagreements?.length > 0 && (
        <div className="ai__note ai__warn">
          <b>与规则结论存在分歧，以规则为准：</b>
          <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
            {ai.disagreements.map((item, index) => (
              <li key={index}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="ai__note">
        {ok
          ? `AI 只做解释与排期，不参与分数计算；本次耗时 ${ai.latency_ms || 0}ms，输入画像 ${ai.profile_chars || 0} 字符。`
          : `降级原因：${ai.reason || '未配置模型'}。报告主体不受影响。`}
      </div>

      {ai.caveats?.length > 0 && (
        <div className="ai__note">
          <b>AI 自述局限：</b>
          {ai.caveats.join('；')}
        </div>
      )}
    </section>
  )
}