import { useCallback, useEffect, useRef, useState } from 'react'
import { getRecent, getTask, startAnalysis } from '../api.js'
import { navigate, formatDate, scoreColor } from '../router.js'

const STAGES = [
  ['fetching', '采集仓库'],
  ['listing', '清点文件'],
  ['scanning', '规则扫描'],
  ['scoring', '计算评分'],
  ['ai', 'AI 解读'],
]

const EXAMPLES = [
  'https://github.com/psf/requests',
  'https://github.com/expressjs/express',
  'https://github.com/curl/curl',
]

export default function Home({ health }) {
  const [url, setUrl] = useState('')
  const [task, setTask] = useState(null)
  const [error, setError] = useState('')
  const [recent, setRecent] = useState([])
  const timer = useRef(null)

  useEffect(() => {
    getRecent(8)
      .then((data) => setRecent(data.items || []))
      .catch(() => setRecent([]))
    return () => clearInterval(timer.current)
  }, [])

  const poll = useCallback((taskId) => {
    clearInterval(timer.current)
    timer.current = setInterval(async () => {
      try {
        const data = await getTask(taskId)
        setTask(data)
        if (data.status === 'done' && data.report_id) {
          clearInterval(timer.current)
          navigate(`/r/${data.report_id}`)
        } else if (data.status === 'error') {
          clearInterval(timer.current)
          setError(data.error?.message || '分析失败')
          setTask(null)
        }
      } catch (err) {
        clearInterval(timer.current)
        setError(err.message)
        setTask(null)
      }
    }, 700)
  }, [])

  const submit = async (event) => {
    event?.preventDefault()
    const value = url.trim()
    if (!value) return
    await run({ url: value })
  }

  const runDemo = async () => {
    await run({ local: health?.demo?.target || 'fixtures/trap-repo' })
  }

  const run = async (payload) => {
    setError('')
    setTask({ status: 'queued', stage: 'queued', pct: 0, detail: '提交中' })
    try {
      const data = await startAnalysis(payload)
      setTask({ status: 'queued', stage: 'queued', pct: 1, detail: '排队中' })
      poll(data.task_id)
    } catch (err) {
      setError(err.message)
      setTask(null)
    }
  }

  const busy = Boolean(task)
  const activeIndex = STAGES.findIndex(([key]) => key === task?.stage)

  return (
    <div className="shell shell--narrow">
      <section className="hero">
        <div className="hero__eyebrow">Onboarding Readiness</div>
        <h1>
          把这个仓库
          <br />
          <em>拉进来要多久</em>？
        </h1>
        <p>
          粘贴一个公开 Git 仓库地址，自动体检文档、依赖、启动脚本、跨平台性、硬编码路径与密钥风险，
          给出接入就绪度评分和可执行的修复顺序。
        </p>

        <form className="analyzer" onSubmit={submit}>
          <div className="analyzer__row">
            <input
              className="input"
              placeholder="https://github.com/owner/repo"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              disabled={busy}
              spellCheck={false}
              autoFocus
            />
            <button className="btn" type="submit" disabled={busy || !url.trim()}>
              {busy ? '分析中…' : '开始体检'}
            </button>
          </div>
          <div className="examples">
            <span className="examples__label">试试：</span>
            {EXAMPLES.map((item) => (
              <button
                key={item}
                type="button"
                className="example"
                disabled={busy}
                onClick={() => setUrl(item)}
              >
                {item.replace('https://github.com/', '')}
              </button>
            ))}
            {health?.demo?.local && (
              <button
                type="button"
                className="example"
                style={{ borderStyle: 'dashed', color: '#b42318' }}
                disabled={busy}
                onClick={runDemo}
                title="一个故意集齐所有问题的样本仓库：唯一 Windows 入口、硬编码路径、.env 入库、文档命令失效"
              >
                陷阱仓（全问题样本）
              </button>
            )}
          </div>
        </form>

        {error && (
          <div className="alert">
            <strong>没能完成分析</strong>
            {error}
          </div>
        )}

        {task && (
          <div className="progress-card fade-in">
            <div className="progress-head">
              <span className="progress-title">{task.detail || '准备中'}</span>
              <span className="progress-pct">{task.pct || 0}%</span>
            </div>
            <div className="bar">
              <div className="bar__fill" style={{ width: `${Math.max(task.pct || 0, 3)}%` }} />
            </div>
            <div className="progress-steps">
              {STAGES.map(([key, label], index) => {
                const state =
                  activeIndex > index || task.status === 'done'
                    ? 'done'
                    : activeIndex === index
                      ? 'active'
                      : 'idle'
                return (
                  <span key={key} className={`progress-step progress-step--${state}`}>
                    <span className="dot" />
                    {label}
                  </span>
                )
              })}
            </div>
          </div>
        )}

        {recent.length > 0 && (
          <>
            <div className="section-title">
              最近体检 <span>{recent.length} 份报告</span>
            </div>
            <div className="recent">
              {recent.map((item) => (
                <a key={item.id} className="recent__item" href={`/r/${item.id}`}>
                  <span>
                    <div className="recent__repo">{item.repo_key}</div>
                    <div className="recent__meta">
                      {item.base_commit?.slice(0, 7)} · {formatDate(item.created_at)}
                    </div>
                  </span>
                  <span className="chip chip--off">{verdictText(item.verdict)}</span>
                  <span className="recent__score" style={{ color: scoreColor(item.score) }}>
                    {item.score}
                  </span>
                </a>
              ))}
            </div>
          </>
        )}
      </section>
    </div>
  )
}

function verdictText(verdict) {
  return (
    {
      READY: '可接入',
      MINOR_FIX: '小修可用',
      NEEDS_WORK: '需改造',
      NOT_READY: '不建议',
      BLOCKED: '禁止接入',
    }[verdict] || verdict
  )
}