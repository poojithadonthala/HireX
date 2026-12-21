export function buildApiUrl(base, path) {
  const normalizedBase = String(base || '').replace(/\/+$/, '')
  const normalizedPath = String(path || '').startsWith('/') ? String(path || '') : `/${path}`
  return `${normalizedBase}${normalizedPath}`
}

export async function apiFetch({ base = '', path, token, options = {}, onUnauthorized, fetchImpl = globalThis.fetch }) {
  const headers = { ...(options.headers || {}) }
  const hasFormData = typeof FormData !== 'undefined' && options.body instanceof FormData
  if (options.body && !hasFormData && !headers['Content-Type'] && !headers['content-type']) {
    headers['Content-Type'] = 'application/json'
  }
  if (token) headers.Authorization = `Bearer ${token}`

  let response
  try {
    response = await fetchImpl(buildApiUrl(base, path), { ...options, headers })
  } catch {
    throw new Error('Could not reach the HireX API. Check that the backend is running and VITE_API_URL points to it.')
  }

  if (response.status === 401 && token) onUnauthorized?.()
  return response
}

export function filterApplications(applications, query) {
  const normalizedQuery = String(query || '').trim().toLocaleLowerCase()
  if (!normalizedQuery) return applications
  return applications.filter(application =>
    `${application.student_name || ''} ${application.job_title || ''}`.toLocaleLowerCase().includes(normalizedQuery),
  )
}

export function isAnalysisStale(record) {
  return Boolean(record?.is_stale || record?.analysis_stale || record?.qualification_status === 'STALE')
}

const FIELD_LABELS = { name: 'Full name', phone_number: 'Phone number', phone: 'Phone number', register_number: 'Registration number', academic_year: 'Academic year', additional_email: 'Additional email', email: 'Email', password: 'Password' }

function fieldLabel(loc) {
  const key = Array.isArray(loc) ? [...loc].reverse().find(part => typeof part === 'string' && !['body', 'query', 'path'].includes(part)) : ''
  if (!key) return ''
  return FIELD_LABELS[key] || key.replace(/_/g, ' ').replace(/^./, letter => letter.toUpperCase())
}

/** Readable text for any FastAPI error `detail`: a string, a validation list, or {message, issues}. */
export function describeApiError(detail, fallback = 'Request failed.') {
  if (typeof detail === 'string') return detail.trim() || fallback
  if (Array.isArray(detail)) {
    const lines = detail.map(item => {
      if (typeof item === 'string') return item
      const message = String(item?.msg || '').replace(/^Value error,\s*/i, '').trim()
      if (!message) return ''
      const label = fieldLabel(item?.loc)
      return label ? `${label}: ${message}` : message
    }).filter(Boolean)
    return lines.length ? [...new Set(lines)].join(' ') : fallback
  }
  if (detail && typeof detail === 'object') {
    const issues = Array.isArray(detail.issues) ? detail.issues.filter(item => typeof item === 'string' && item.trim()) : []
    const message = typeof detail.message === 'string' ? detail.message.trim() : ''
    if (message && issues.length) return `${message} ${issues.join(' ')}`
    return message || issues.join(' ') || fallback
  }
  return fallback
}

/** A scheduled AI interview whose 15-minute join window has passed can no longer be started. */
export function isInterviewMissed(row, now = Date.now()) {
  if (!row || row.status !== 'scheduled' || !row.scheduled_at) return false
  const start = new Date(row.scheduled_at).getTime()
  return Number.isFinite(start) && now > start + 15 * 60 * 1000
}
