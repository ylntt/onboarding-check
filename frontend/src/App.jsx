import { useEffect, useState } from 'react'
import { getHealth } from './api.js'
import { parsePath } from './router.js'
import Home from './pages/Home.jsx'
import Report from './pages/Report.jsx'

export default function App() {
  const [route, setRoute] = useState(() => parsePath(window.location.pathname))
  const [health, setHealth] = useState(null)

  useEffect(() => {
    const onPop = () => setRoute(parsePath(window.location.pathname))
    window.addEventListener('popstate', onPop)
    getHealth()
      .then(setHealth)
      .catch(() => setHealth(null))
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  return (
    <>
      <header className="topbar">
        <div className="shell topbar__inner">
          <a className="brand" href="/">
            <span className="brand__mark">检</span>
            <span>
              Git 接入体检
              <span className="brand__sub"> · Repository Onboarding Check</span>
            </span>
          </a>
          {health ? (
            <span className={health.llm?.enabled ? 'chip chip--ok' : 'chip chip--off'}>
              <span className="dot" />
              {health.llm?.enabled ? `AI 已接入 · ${health.llm.model}` : 'AI 未启用（规则模式）'}
            </span>
          ) : (
            <span className="chip chip--off">
              <span className="dot" />
              连接中
            </span>
          )}
        </div>
      </header>

      {route.name === 'report' ? <Report id={route.id} /> : <Home health={health} />}

      <div className="shell">
        <footer className="footer">
          <span>
            git-onboarding-check v{health?.version || '1.0.0'} · 规则集 v
            {health?.ruleset || '1.0.0'}
          </span>
          <span>只做静态分析，不执行仓库代码 · 结果可导出 Markdown</span>
        </footer>
      </div>
    </>
  )
}