export function buildApiUrl(base, path) {
  const normalizedBase = String(base || '').replace(/\/+$/, '')
  const normalizedPath = String(path || '').startsWith('/') ? String(path || '') : `/${path}`
  return `${normalizedBase}${normalizedPath}`
}

export const SERVER_UNREACHABLE = 'HireX cannot reach its server right now. Check your internet connection, then try again in a moment.'
export const OFFLINE = "You're offline. Reconnect to the internet to keep working; this page will catch up by itself."
export const SESSION_EXPIRED = 'Your session has expired. Sign in again to continue.'

// Reads give up after 30 seconds. Writes wait longer because some of them call the AI provider or the code runner,
// and file uploads have no limit: a large recording on a slow connection can take many minutes.
const READ_TIMEOUT_MS = 30_000
const WRITE_TIMEOUT_MS = 120_000

// One app-wide "server unreachable" banner (see App.jsx) replaces the same message repeated in every section.
let serverReachable = true
function reportConnection(reachable) {
  if (reachable !== serverReachable) announceConnection(reachable)
}
/** Tells every section that failed to load that the server answers again (useRetryWhenBack.js listens). */
export const announceServerBack = () => announceConnection(true)
function announceConnection(reachable) {
  serverReachable = reachable
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function' && typeof CustomEvent === 'function') {
    window.dispatchEvent(new CustomEvent('hirex:connection', { detail: { reachable } }))
  }
}

function unreachable(status) {
  const error = new Error(SERVER_UNREACHABLE)
  error.unreachable = true
  if (status) error.status = status
  return error
}

const isJson = response => Boolean(response.headers?.get?.('content-type')?.includes('json'))

/** The message a section should show for an error: '' for "server unreachable", which the app-wide banner covers. */
export const shownError = message => (message === SERVER_UNREACHABLE ? '' : message)

/**
 * Page-wide messages (App.jsx `error` / `success`) belong to the page they were shown on.
 * Call after each render with the page the message was shown on (`owner`), the current page, the current message text and
 * the text seen last time. A new message takes the current page, so one set together with a page change (Apply opens
 * My applications with "Application submitted") stays. Moving to another page while an older message is up clears it.
 */
export function pageMessageStep({ owner, page, message, previousMessage }) {
  if (message && message !== previousMessage) return { owner: page, clear: false }
  return { owner, clear: Boolean(message) && owner !== page }
}

export async function apiFetch({ base = '', path, token, options = {}, onUnauthorized, fetchImpl = globalThis.fetch, timeoutMs }) {
  const headers = { ...(options.headers || {}) }
  const hasFormData = typeof FormData !== 'undefined' && options.body instanceof FormData
  if (options.body && !hasFormData && !headers['Content-Type'] && !headers['content-type']) {
    headers['Content-Type'] = 'application/json'
  }
  if (token) headers.Authorization = `Bearer ${token}`

  const reading = !options.method || options.method.toUpperCase() === 'GET'
  const limit = timeoutMs ?? (hasFormData ? 0 : reading ? READ_TIMEOUT_MS : WRITE_TIMEOUT_MS)
  const controller = limit && !options.signal ? new AbortController() : null
  let timedOut = false
  const timer = controller && setTimeout(() => { timedOut = true; controller.abort() }, limit)

  let response
  try {
    response = await fetchImpl(buildApiUrl(base, path), { ...options, headers, ...(controller ? { signal: controller.signal } : {}) })
  } catch {
    if (timedOut) {
      const error = new Error(reading
        ? 'The server took too long to answer. Please try again.'
        : 'This is taking longer than usual. Check whether your change was saved before you try again.')
      error.status = 408
      throw error
    }
    // Setup advice for developers stays in the console; people using HireX get a plain message.
    console.warn(`HireX API unreachable at ${buildApiUrl(base, path)}. Check that the backend is running and VITE_API_URL points to it.`)
    reportConnection(false)
    throw unreachable()
  } finally {
    clearTimeout(timer)
  }

  // HireX always explains its own errors as JSON. A 5xx without it comes from whatever stands in front of the API
  // (the dev proxy, nginx, a host's gateway) and means the API itself is not answering.
  if (response.status >= 500 && !isJson(response)) {
    reportConnection(false)
    throw unreachable(response.status === 500 ? undefined : response.status)
  }
  if (response.status === 503) {
    const body = await response.clone().json().catch(() => null)
    if (body?.code === 'maintenance') {
      if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('hirex:maintenance'))
      throw unreachable(503)
    }
  }
  reportConnection(true)

  if (response.status === 401 && token) onUnauthorized?.()
  return response
}

const STATUS_TEXT = {
  400: 'HireX could not read that request. Check the details and try again.',
  403: 'Your account does not have permission to do that.',
  404: 'HireX could not find that. It may have been removed.',
  413: 'That is too large to send. Choose a smaller file or shorten the text.',
  429: 'Too many requests. Wait a little, then try again.',
}

function waitText(seconds) {
  if (seconds < 60) return `You can try again in ${seconds} second${seconds === 1 ? '' : 's'}.`
  const minutes = Math.ceil(seconds / 60)
  return `You can try again in about ${minutes === 1 ? 'a minute' : `${minutes} minutes`}.`
}

/** The Error for a response that is not ok: a readable message, plus `status` so the page can choose what to show. */
export async function apiError(response, { signedIn = false, fallback } = {}) {
  const body = await response.json().catch(() => null)
  const { status } = response
  // "Not Found" and "Method Not Allowed" are the framework's own wording, not a message written for people.
  const detail = ['Not Found', 'Method Not Allowed'].includes(body?.detail) ? '' : body?.detail
  let message = status === 401 && signedIn ? SESSION_EXPIRED
    : describeApiError(detail, fallback || STATUS_TEXT[status] || 'Something went wrong. Please try again in a moment.')
  const wait = Number(response.headers?.get?.('retry-after'))
  if (status === 429 && wait > 0) message = `${message} ${waitText(Math.ceil(wait))}`
  const error = new Error(message)
  error.status = status
  return error
}

/** The JSON body of a response; throws apiError when it failed, and a 502 when the answer is not JSON at all. */
export async function readJson(response, options) {
  if (!response.ok) throw await apiError(response, options)
  if (response.status === 204) return null
  try {
    return await response.json()
  } catch {
    const error = new Error('HireX received an answer it could not read. Please try again in a moment.')
    error.status = 502
    throw error
  }
}

export const APPLICATION_STATUS_FILTERS = [
  ['', 'All statuses'],
  ['awaiting', 'Awaiting screening'],
  ['qualified', 'Qualified'],
  ['not_qualified', 'Not qualified'],
  ['stale', 'Reanalysis required'],
  ['shortlisted', 'Shortlisted'],
  ['hired', 'Hired'],
  ['rejected', 'Not selected'],
]

export function applicationMatchesStatus(application, status) {
  const stale = isAnalysisStale(application)
  switch (status || '') {
    case '': return true
    case 'awaiting': return !stale && (application.score === null || application.score === undefined)
    case 'qualified': return !stale && application.qualification_status === 'QUALIFIED'
    case 'not_qualified': return !stale && application.qualification_status === 'NOT QUALIFIED'
    case 'stale': return stale
    default: return application.decision === status
  }
}

export function filterApplications(applications, query, status = '') {
  const normalizedQuery = String(query || '').trim().toLocaleLowerCase()
  return (applications || []).filter(application =>
    applicationMatchesStatus(application, status) && (!normalizedQuery ||
      [application.student_name, application.job_title, application.student_email, application.register_number]
        .filter(Boolean).join(' ').toLocaleLowerCase().includes(normalizedQuery)),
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

/** A message when a filter's score or date range is back to front, otherwise ''. Dates are yyyy-mm-dd strings. */
export function filterRangeProblem({ min_score: min, max_score: max, date_from: from, date_to: to } = {}) {
  if (min !== '' && min != null && max !== '' && max != null && Number(min) > Number(max)) return 'Minimum score cannot be higher than the maximum score.'
  if (from && to && from > to) return 'From date cannot be after the To date.'
  return ''
}

const monthIndex = date => date.getFullYear() * 12 + date.getMonth()

/** The month a date picker should show: the first of `view`'s month, moved back to `max`'s month when it is later. `max` may be null. */
export function clampPickerMonth(view, max) {
  if (max && monthIndex(view) > monthIndex(max)) return new Date(max.getFullYear(), max.getMonth(), 1)
  return new Date(view.getFullYear(), view.getMonth(), 1)
}

/** True when a date picker may show this month: always without a `max`, otherwise up to and including `max`'s month. */
export function pickerMonthAllowed(year, month, max) {
  return !max || year * 12 + month <= monthIndex(max)
}

/** True when a saved test answer holds something: text, a choice, a list of choices or code (coding answers are { language, source }). */
export function isAnswered(answer) {
  if (answer === null || answer === undefined) return false
  if (typeof answer === 'string') return answer.trim() !== ''
  if (Array.isArray(answer)) return answer.length > 0
  if (typeof answer === 'object') return 'source' in answer ? isAnswered(answer.source) : Object.values(answer).some(isAnswered)
  return true
}

/** The confirmation shown before a student submits a test, naming unanswered and marked questions. */
export function submitConfirmText(attempt) {
  const questions = attempt?.adaptive ? [] : (attempt?.questions || [])
  const unanswered = questions.filter(question => !isAnswered(question.answer)).length
  const marked = questions.filter(question => question.marked_for_review).length
  const parts = []
  if (unanswered) parts.push(`${unanswered} unanswered question${unanswered === 1 ? '' : 's'}`)
  if (marked) parts.push(`${marked} question${marked === 1 ? '' : 's'} marked for review`)
  const lead = parts.length ? `You have ${parts.join(' and ')}. ` : questions.length ? 'All questions are answered. ' : ''
  return `${lead}Submit this assessment now? You cannot change your answers after submission.`
}

/** A camera/microphone error from getUserMedia as plain advice; other errors keep their own message. */
export function describeMediaError(error, fallback = 'The camera or microphone could not start.') {
  switch (error?.name) {
    case 'NotAllowedError':
    case 'PermissionDeniedError':
    case 'SecurityError':
      return 'Camera and microphone access is blocked for this site. Click the camera or lock icon in the address bar, set Camera and Microphone to Allow, then reload the page and try again.'
    case 'NotFoundError':
    case 'DevicesNotFoundError':
    case 'OverconstrainedError':
      return 'No camera or microphone was found. Connect one (or turn it on), then try again.'
    case 'NotReadableError':
    case 'TrackStartError':
    case 'AbortError':
      return 'The camera or microphone is in use by another app, such as a video call. Close that app, then try again.'
    default:
      return error?.message || fallback
  }
}

export const RESUME_LIMIT_BYTES = 8 * 1024 * 1024
export const JD_LIMIT_BYTES = 5 * 1024 * 1024

/** A message when a chosen file is not one of the allowed types or is over the size limit, otherwise ''. */
export function fileProblem(file, { types, limit, label = 'File' }) {
  if (!file) return ''
  const ext = String(file.name || '').toLowerCase().match(/\.[a-z0-9]+$/)?.[0] || ''
  if (types && !types.includes(ext)) return `${label} must be a ${types.map(type => type.slice(1).toUpperCase()).join(', ').replace(/, ([^,]*)$/, ' or $1')} file.`
  if (limit && file.size > limit) return `${label} must be ${Math.round(limit / 1024 / 1024)} MB or smaller (this one is ${(file.size / 1024 / 1024).toFixed(1)} MB).`
  if (file.size === 0) return `${label} is empty.`
  return ''
}

