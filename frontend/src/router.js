export function navigate(path, replace = false) {
  if (replace) window.history.replaceState({}, '', path)
  else window.history.pushState({}, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

export function parsePath(pathname) {
  const match = /^\/r\/([\w-]+)\/?$/.exec(pathname)
  if (match) return { name: 'report', id: match[1] }
  return { name: 'home' }
}

export const SEVERITY_ORDER = ['P0', 'P1', 'P2', 'INFO']

export const SEVERITY_LABEL = {
  P0: '阻塞',
  P1: '重要',
  P2: '次要',
  INFO: '提示',
}

export const CATEGORY_LABEL = {
  docs: '文档',
  deps: '依赖',
  run: '启动',
  windows: '跨平台',
  paths: '路径',
  secrets: '密钥',
}

export function scoreColor(score) {
  if (score === null || score === undefined) return '#98a2b3'
  if (score >= 85) return '#067647'
  if (score >= 70) return '#4d7c0f'
  if (score >= 50) return '#dc6803'
  return '#d92d20'
}

export function formatDate(iso) {
  if (!iso) return '未知'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}