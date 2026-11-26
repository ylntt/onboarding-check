const HINTS = {
  READY: '文档、依赖、启动链路都齐，基本可以拉下来就跑。',
  MINOR_FIX: '有几处小坑，按清单处理半天内可开工。',
  NEEDS_WORK: '存在结构性缺口，建议先集中改造 1–3 天再接入。',
  NOT_READY: '问题比较密集，直接接入会反复返工。',
  BLOCKED: '检出疑似明文凭据，接入前必须先轮换密钥并清理提交历史。',
}

export default function Verdict({ score }) {
  const blocked = score.blocked
  const accent = score.verdict_color || '#667085'
  return (
    <div className={`verdict ${blocked ? 'verdict--blocked' : ''}`}>
      <span className="verdict__bar" style={{ background: accent }} />
      <div style={{ flex: 1 }}>
        <div className="verdict__label" style={{ color: blocked ? '#b42318' : undefined }}>
          {score.verdict_label}
        </div>
        <div className="verdict__hint">
          {blocked ? HINTS.BLOCKED : HINTS[score.verdict] || ''}
        </div>
      </div>
      {score.insufficient && <span className="chip chip--off">样本不足，结论偏保守</span>}
    </div>
  )
}