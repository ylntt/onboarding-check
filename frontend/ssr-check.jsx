/**
 * 渲染自检：把真实报告 JSON 喂给所有展示组件，用 react-dom/server 渲染一遍。
 * 目的：在没有人肉点开页面的情况下，捕获 props 不匹配 / undefined 访问这类白屏事故。
 */
import React from 'react'
import { renderToString } from 'react-dom/server'
import { readFileSync } from 'node:fs'
import { ScoreRing, Counts, DimensionBars } from './src/components/Score.jsx'
import Verdict from './src/components/Verdict.jsx'
import Facts from './src/components/Facts.jsx'
import AiCard from './src/components/AiCard.jsx'
import Heatmap from './src/components/Heatmap.jsx'

const report = JSON.parse(readFileSync(process.env.REPORT_JSON, 'utf8'))

const html = renderToString(
  React.createElement(
    'div',
    null,
    React.createElement(Verdict, { score: report.score }),
    React.createElement(ScoreRing, { value: report.score.total }),
    React.createElement(Counts, { summary: report.score.summary }),
    React.createElement(DimensionBars, { dimensions: report.score.dimensions }),
    React.createElement(AiCard, { ai: report.ai, facts: report.facts }),
    React.createElement(Facts, { facts: report.facts, summary: report.score.summary }),
    React.createElement(Heatmap, { files: report.files_risk }),
  ),
)

const markers = {
  接入就绪度: html.includes('接入就绪度'),
  风险清单: html.includes('风险清单'),
  AI区块: html.includes('AI 接入建议'),
  文件热力图: html.includes('问题最集中的文件'),
  维度: html.includes('维度')
    ? true
    : html.includes('文档完整度'),
  事实计数: (html.match(/fact__title/g) || []).length,
}

console.log('SSR_OK length=' + html.length)
console.log('markers=' + JSON.stringify(markers))
if (!markers.接入就绪度 || !markers.风险清单 || !markers.AI区块) {
  console.error('RENDER_INCOMPLETE')
  process.exit(1)
}