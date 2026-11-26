const BASE = ''

async function request(path, options) {
  const res = await fetch(BASE + path, options)
  const text = await res.text()
  let data = {}
  try {
    data = text ? JSON.parse(text) : {}
  } catch {
    data = { detail: text }
  }
  if (!res.ok) {
    const detail = data.detail
    const message =
      typeof detail === 'string'
        ? detail
        : detail && detail.message
          ? detail.message
          : `请求失败（HTTP ${res.status}）`
    const error = new Error(message)
    error.kind = detail && detail.kind
    throw error
  }
  return data
}

export function startAnalysis(payload) {
  const body = typeof payload === 'string' ? { url: payload } : payload
  return request('/api/analyze', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function getTask(id) {
  return request(`/api/tasks/${encodeURIComponent(id)}`)
}

export function getReport(id) {
  return request(`/api/reports/${encodeURIComponent(id)}`)
}

export function getRecent(limit = 8) {
  return request(`/api/reports?limit=${limit}`)
}

export function getHealth() {
  return request('/api/health')
}

export function exportUrl(id, format = 'md') {
  return `/api/reports/${encodeURIComponent(id)}/export?format=${format}`
}