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
