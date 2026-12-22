import test, { afterEach } from 'node:test'
import assert from 'node:assert/strict'
import { SERVER_UNREACHABLE, SESSION_EXPIRED, apiError, apiFetch, readJson } from '../src/apiClient.js'
import { ERROR_PAGES, canRetry, errorKind, googleErrorText } from '../src/errors.js'
import { isHomePath, readAddress } from '../src/routes.js'

const json = (body, status = 200, headers = {}) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json', ...headers } })
const answers = response => async () => response

/** Runs `action` with a stand-in window and returns the names of the events it sent. */
async function eventsFrom(action) {
  const events = []
  globalThis.window = { dispatchEvent: event => { events.push({ type: event.type, ...event.detail }) } }
  try { await action() } catch { /* the thrown error is checked by the test itself */ }
  return events
}
afterEach(async () => {
  delete globalThis.window
  await apiFetch({ path: '/api/health', fetchImpl: answers(json({ status: 'ok' })) }) // the next test starts with a reachable server
})

// ---- Addresses

test('the start page and Google sign-in answers name no page', () => {
  for (const hash of ['', '#', '#/', '#google_code=abc', '#google_error=403']) {
    assert.equal(readAddress('admin', { pathname: '/', hash }), null, hash)
    assert.equal(readAddress(null, { pathname: '/', hash }), null, hash)
  }
  assert.equal(readAddress('student', { pathname: '/index.html', hash: '' }), null)
})

test('any other path is not found, whoever is signed in', () => {
  for (const role of ['admin', 'student', null]) {
    assert.deepEqual(readAddress(role, { pathname: '/pricing', hash: '' }), { problem: 'not-found' })
    assert.deepEqual(readAddress(role, { pathname: '/a/b/c', hash: '#/job-roles' }), { problem: 'not-found' })
  }
})

test('an unknown page or a badly written record number is not found', () => {
  for (const hash of ['#/nowhere', '#/students/abc', '#/students/0/1', '#/students/99999999999999999999', '#/job-roles/3'])
    assert.deepEqual(readAddress('admin', { pathname: '/', hash }), { problem: 'not-found' }, hash)
})

test("the other role's page is forbidden, but its home address opens your own home", () => {
  assert.deepEqual(readAddress('student', { pathname: '/', hash: '#/job-roles' }), { problem: 'forbidden' })
  assert.deepEqual(readAddress('student', { pathname: '/', hash: '#/students/12' }), { problem: 'forbidden' })
  assert.equal(readAddress('student', { pathname: '/', hash: '#/overview' }), null)
})

test('a page the role can open is returned with its record number', () => {
  assert.deepEqual(readAddress('admin', { pathname: '/', hash: '#/students/12' }), { page: 'Candidate Detail', id: 12 })
  assert.deepEqual(readAddress('admin', { pathname: '/', hash: '#/job-roles' }), { page: 'Job Roles', id: null })
})

test('signed out, a known address waits for sign-in and an unknown one is not found', () => {
  assert.equal(readAddress(null, { pathname: '/', hash: '#/job-roles' }).page, 'Job Roles')
  assert.equal(readAddress(null, { pathname: '/', hash: '#/my-results' }).page, 'Final Analysis')
  assert.deepEqual(readAddress(null, { pathname: '/', hash: '#/nowhere' }), { problem: 'not-found' })
})

test('the app can be hosted in a sub-folder', () => {
  assert.equal(isHomePath('/hirex/', '/hirex/'), true)
  assert.equal(isHomePath('/hirex', '/hirex/'), true)
  assert.equal(isHomePath('/hirex/index.html', '/hirex/'), true)
  assert.equal(isHomePath('/hirex/other', '/hirex/'), false)
})

// ---- What each failure looks like

test('every status in the brief has its own page', () => {
  const expected = { 400: 'bad-request', 403: 'forbidden', 404: 'missing', 408: 'timeout', 422: 'bad-request', 429: 'rate-limited', 500: 'server', 502: 'bad-gateway', 503: 'unavailable', 504: 'timeout' }
  for (const [status, kind] of Object.entries(expected)) assert.equal(errorKind({ status: Number(status) }), kind, status)
  assert.equal(errorKind({ unreachable: true }), 'network')
  assert.equal(errorKind({ unreachable: true }, false), 'offline')
  assert.equal(errorKind(new Error('anything')), 'server')
  for (const kind of [...Object.values(expected), 'network', 'offline', 'maintenance', 'crash', 'not-found', 'account'])
    assert.ok(ERROR_PAGES[kind].title && ERROR_PAGES[kind].text && ERROR_PAGES[kind].tab, kind)
})

test('the 404 page uses the requested wording', () => {
  assert.equal(ERROR_PAGES['not-found'].title, 'Oops! Page Not Found')
  assert.equal(ERROR_PAGES['not-found'].text, "The page you're looking for doesn't exist, has been moved, or the URL may be incorrect.")
})

test('Try again is offered only when it can help', () => {
  for (const status of [undefined, 408, 429, 500, 502, 503, 504]) assert.equal(canRetry({ status }), true, String(status))
  for (const status of [400, 403, 404, 422]) assert.equal(canRetry({ status }), false, String(status))
})

test('Google sign-in failures are explained without the server wording', () => {
  assert.match(googleErrorText('403'), /verified HireX account/)
  assert.match(googleErrorText('<script>'), /sign in with your email and password/)
})

// ---- Requests

test('a slow request stops waiting and says so', async () => {
  const hangs = (_url, { signal }) => new Promise((_, reject) => { signal.addEventListener('abort', () => reject(new Error('aborted'))) })
  await assert.rejects(apiFetch({ path: '/api/jobs', fetchImpl: hangs, timeoutMs: 10 }), error => error.status === 408 && !error.unreachable && /too long/.test(error.message))
  await assert.rejects(apiFetch({ path: '/api/jobs', options: { method: 'POST', body: '{}' }, fetchImpl: hangs, timeoutMs: 10 }), /Check whether your change was saved/)
})

test('file uploads have no time limit and a caller keeps its own signal', async () => {
  let sent
  const record = async (_url, options) => { sent = options; return json({}) }
  await apiFetch({ path: '/api/upload', options: { method: 'POST', body: new FormData() }, fetchImpl: record })
  assert.equal('signal' in sent, false)
  const { signal } = new AbortController()
  await apiFetch({ path: '/api/jobs', options: { signal }, fetchImpl: record })
  assert.equal(sent.signal, signal)
})

test('a gateway error page means the server is unreachable; a HireX error does not', async () => {
  const gateway = () => apiFetch({ path: '/api/jobs', fetchImpl: answers(new Response('<html>Bad gateway</html>', { status: 502, headers: { 'content-type': 'text/html' } })) })
  await assert.rejects(gateway(), error => error.status === 502 && error.unreachable && error.message === SERVER_UNREACHABLE)
  const response = await apiFetch({ path: '/api/jobs', fetchImpl: answers(json({ detail: 'Try again.' }, 500)) })
  assert.equal(response.status, 500)
})

test('pages are told when the server goes away and when it is back', async () => {
  const down = () => apiFetch({ path: '/api/jobs', fetchImpl: async () => { throw new TypeError('Failed to fetch') } })
  const up = () => apiFetch({ path: '/api/jobs', fetchImpl: answers(json([])) })
  assert.deepEqual(await eventsFrom(async () => { await down().catch(() => {}); await down().catch(() => {}); await up(); await up() }),
    [{ type: 'hirex:connection', reachable: false }, { type: 'hirex:connection', reachable: true }])
})

test('maintenance is announced, but an ordinary 503 is not', async () => {
  const maintenance = () => apiFetch({ path: '/api/jobs', fetchImpl: answers(json({ detail: 'Maintenance.', code: 'maintenance' }, 503)) })
  assert.deepEqual((await eventsFrom(maintenance)).map(event => event.type), ['hirex:maintenance'])
  const busy = () => apiFetch({ path: '/api/jobs', fetchImpl: answers(json({ detail: 'HireX is busy.' }, 503)) })
  assert.deepEqual(await eventsFrom(busy), [])
})

// ---- Messages

test('an expired session keeps its own message, a wrong password keeps the server one', async () => {
  const expired = await apiError(json({ detail: 'Invalid or expired session' }, 401), { signedIn: true })
  assert.equal(expired.message, SESSION_EXPIRED)
  assert.equal(expired.status, 401)
  assert.equal((await apiError(json({ detail: 'Invalid email or password' }, 401))).message, 'Invalid email or password')
})

test('too many requests says how long to wait', async () => {
  const limited = seconds => apiError(json({ detail: 'Too many attempts.' }, 429, { 'retry-after': String(seconds) }))
  assert.equal((await limited(30)).message, 'Too many attempts. You can try again in 30 seconds.')
  assert.equal((await limited(60)).message, 'Too many attempts. You can try again in about a minute.')
  assert.equal((await limited(840)).message, 'Too many attempts. You can try again in about 14 minutes.')
  assert.equal((await apiError(json({ detail: 'Too many attempts.' }, 429))).message, 'Too many attempts.')
})

test('framework wording and unreadable answers never reach the page', async () => {
  assert.equal((await apiError(json({ detail: 'Not Found' }, 404))).message, 'HireX could not find that. It may have been removed.')
  assert.match((await apiError(new Response('<html>413 Request Entity Too Large</html>', { status: 413 }))).message, /too large to send/)
  assert.equal((await apiError(new Response('Traceback (most recent call last)', { status: 500 }))).message, 'Something went wrong. Please try again in a moment.')
  await assert.rejects(readJson(new Response('<html></html>', { status: 200 })), error => error.status === 502)
})

test('readJson returns the body, and null when there is none', async () => {
  assert.deepEqual(await readJson(json({ id: 1 })), { id: 1 })
  assert.equal(await readJson(new Response(null, { status: 204 })), null)
})
