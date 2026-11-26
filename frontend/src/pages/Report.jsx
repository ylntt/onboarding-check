import { useEffect, useState } from 'react'
import { exportUrl, getReport, getTask, startAnalysis } from '../api.js'
import { formatDate } from '../router.js'
import { DimensionBars, Counts, ScoreRing } from '../components/Score.jsx'
import Verdict from '../components/Verdict.jsx'
import Facts from '../components/Facts.jsx'
import AiCard from '../components/AiCard.jsx'
import Heatmap from '../components/Heatmap.jsx'

export default function Report({ id }) {
  const [report, setReport] = useState(null)
  const [error, setError] = useState('')
  const [refreshing, setRefreshing] = useState(false)

  useEffect(() => {
    let alive = true
    setReport(null)
    setError('')
    getReport(id)
      .then((data) => alive && setReport(data))
      .catch((err) => alive && setError(err.message))
    return () => {
      alive = false
    }
  }, [id])

  const recheck = async () => {
    if (!report) return
    setRefreshing(true)
    try {
      const { task_id } = await startAnalysis({ url: report.repo.html_url })
      for (let i = 0; i < 120; i += 1) {
        await new Promise((resolve) => setTimeout(resolve, 800))
        const task = await getTask(task_id)
        if (task.status === 'done' && task.report_id) {
          window.location.href = `/r/${task.report_id}`
          return
        }
        if (task.status === 'error') throw new Error(task.error?.message || '重跑失败')
      }
      throw new Error('分析超时')
    } catch (err) {
      setError(err.message)
    } finally {
      setRefreshing(false)
    }
  }

  if (error) {
    return (
      <div className="shell">
        <div className="report-head">
          <a className="backlink" href="/">
            ← 返回
          </a>
          <div className="alert" style={{ marginTop: 20 }}>
            <strong>打不开这份报告</strong>
            {error}
          </div>
        </div>
      </div>
    )
  }

  if (!report) {
    return (
      <div className="shell">
        <div className="report-head">
          <div className="skeleton" style={{ height: 18, width: 120 }} />
          <div className="skeleton" style={{ height: 34, width: 320, marginTop: 16 }} />
          <div className="skeleton" style={{ height: 14, width: 480, marginTop: 12 }} />
        </div>
        <div className="panels">
          <div className="skeleton" style={{ height: 300 }} />
          <div className="skeleton" style={{ height: 300 }} />
        </div>
      </div>
    )
  }

  const { repo, score, facts, ai, files_risk: filesRisk, stats, tool } = report

  return (
    <div className="shell">
      <div className="report-head">
        <a className="backlink" href="/">
          ← 换一个仓库
        </a>
        <div className="repo-line">
          <h1>{repo.key}</h1>
          <span className="chip chip--off">{repo.languages?.[0]?.[0] || 'unknown'}</span>
          {repo.stars > 0 && <span className="chip chip--off">★ {repo.stars}</span>}
          <a className="chip" href={repo.html_url} target="_blank" rel="noreferrer">
            打开仓库 ↗
          </a>
        </div>
        {repo.description && <p className="repo-desc">{repo.description}</p>}

        <div className="provenance">
          <span>
            基于 <b>{repo.branch}</b>@<b>{repo.base_commit_short}</b>
          </span>
          <span>提交于 {repo.commit_date ? formatDate(repo.commit_date) : '未知'}</span>
          <span>分析于 {formatDate(report.created_at)}</span>
          <span>
            规则集 v{tool.ruleset_version} · 工具 v{tool.version}
          </span>
          <span>
            {stats.files_scanned} 个文本文件 · {stats.duration_ms} ms
          </span>
          {repo.truncated && <span style={{ color: 'var(--p1)' }}>⚠️ 文件过多已截断</span>}
        </div>

        <Verdict score={score} />
      </div>

      {score.blocked && (
        <section className="card" style={{ borderColor: '#fecdca', background: '#fffbfa' }}>
          <div className="card__title" style={{ color: '#b42318' }}>
            必须先处理的阻塞项
          </div>
          <div className="facts">
            {score.blockers.slice(0, 6).map((item) => (
              <div key={item.id} style={{ display: 'flex', gap: 12, alignItems: 'flex-start' }}>
                <span className="sev sev--P0">P0</span>
                <div>
                  <div style={{ fontWeight: 600 }}>
                    {item.title} <span className="fact__rule">{item.rule_id}</span>
                  </div>
                  <div className="fact__snippet" style={{ marginTop: 6 }}>
                    {item.snippet}
                  </div>
                  <div style={{ fontSize: 13, color: 'var(--muted)', marginTop: 6 }}>{item.fix}</div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="panels">
        <section className="card">
          <div className="card__title">总分</div>
          <ScoreRing value={score.total} />
          <Counts summary={score.summary} />
        </section>
        <section className="card">
          <div className="card__title">维度得分</div>
          <DimensionBars dimensions={score.dimensions} />
        </section>
      </div>

      <AiCard ai={ai} facts={facts} />

      <Facts facts={facts} summary={score.summary} />

      <Heatmap files={filesRisk} />

      <div style={{ display: 'flex', gap: 10, marginTop: 24, flexWrap: 'wrap' }}>
        <a className="btn btn--ghost" href={exportUrl(report.id, 'md')} download>
          导出 Markdown
        </a>
        <a className="btn btn--ghost" href={exportUrl(report.id, 'json')} download>
          导出 JSON
        </a>
        <button className="btn btn--ghost" onClick={recheck} disabled={refreshing}>
          {refreshing ? '重新体检中…' : '重新体检（生成新版本）'}
        </button>
      </div>
    </div>
  )
}