import test from 'node:test'
import assert from 'node:assert/strict'
import { apiFetch, buildApiUrl, describeApiError, filterApplications, isAnalysisStale, isInterviewMissed } from '../src/apiClient.js'

test('normalizes API base and path slashes', () => {
  assert.equal(buildApiUrl('https://api.example.test///', '/api/jobs'), 'https://api.example.test/api/jobs')
  assert.equal(buildApiUrl('', 'api/jobs'), '/api/jobs')
})

test('application search filters react state data without a global', () => {
  const rows = [
    { student_name: 'Asha Rao', job_title: 'Frontend Engineer' },
    { student_name: 'Mina Shah', job_title: 'Data Analyst' },
  ]
  assert.deepEqual(filterApplications(rows, '  FRONTEND '), [rows[0]])
  assert.deepEqual(filterApplications(rows, ''), rows)
  assert.deepEqual(filterApplications(rows, 'missing'), [])
})

test('stale ATS summaries and detail payloads are identified', () => {
  assert.equal(isAnalysisStale({ analysis_stale: true }), true)
  assert.equal(isAnalysisStale({ is_stale: true }), true)
  assert.equal(isAnalysisStale({ qualification_status: 'STALE' }), true)
  assert.equal(isAnalysisStale({ qualification_status: 'QUALIFIED' }), false)
})

test('API request includes bearer token and invokes unauthorized handler on 401', async () => {
  let calledUrl = ''
  let calledOptions
  let invalidated = 0
  const response = { status: 401 }
  const result = await apiFetch({
    base: 'https://api.example.test/',
    path: '/api/auth/me',
    token: 'synthetic-token',
    onUnauthorized: () => { invalidated += 1 },
    fetchImpl: async (url, options) => { calledUrl = url; calledOptions = options; return response },
  })
  assert.equal(result, response)
  assert.equal(calledUrl, 'https://api.example.test/api/auth/me')
  assert.equal(calledOptions.headers.Authorization, 'Bearer synthetic-token')
  assert.equal(invalidated, 1)
})

test('API request does not add JSON content type to FormData', async () => {
  const body = new FormData()
  let calledOptions
  await apiFetch({
    path: '/api/resumes/upload',
    token: 'synthetic-token',
    options: { method: 'POST', body },
    fetchImpl: async (_url, options) => { calledOptions = options; return { status: 200 } },
  })
  assert.equal(calledOptions.headers['Content-Type'], undefined)
})

test('API error details become readable text instead of [object Object]', () => {
  assert.equal(describeApiError('Job not found'), 'Job not found')
  assert.equal(describeApiError('   ', 'Request failed.'), 'Request failed.')
  assert.equal(describeApiError([{ loc: ['body', 'name'], msg: 'String should have at least 2 characters' }]), 'Full name: String should have at least 2 characters')
  assert.equal(describeApiError([{ loc: ['body', 'phone_number'], msg: 'Value error, Enter a valid phone number (6 to 15 digits).' }]), 'Phone number: Enter a valid phone number (6 to 15 digits).')
  assert.equal(describeApiError([{ loc: ['body', 'minimum_score'], msg: 'Input should be less than or equal to 100' }]), 'Minimum score: Input should be less than or equal to 100')
  assert.equal(describeApiError({ message: 'Review the examination before publishing.', issues: ['Question 1 needs an explanation.', 'Passing marks cannot exceed the total marks.'] }), 'Review the examination before publishing. Question 1 needs an explanation. Passing marks cannot exceed the total marks.')
  assert.equal(describeApiError({ issues: ['Only issue.'] }), 'Only issue.')
  assert.equal(describeApiError(undefined, 'Request failed (500).'), 'Request failed (500).')
  assert.equal(describeApiError([], 'Fallback'), 'Fallback')
  assert.equal(describeApiError({ unexpected: true }, 'Fallback'), 'Fallback')
})

test('a scheduled interview is missed only after its 15-minute join window', () => {
  const start = Date.parse('2026-12-21T10:00:00Z')
  const row = { status: 'scheduled', scheduled_at: '2026-12-21T10:00:00Z' }
  assert.equal(isInterviewMissed(row, start + 15 * 60 * 1000), false)
  assert.equal(isInterviewMissed(row, start + 15 * 60 * 1000 + 1), true)
  assert.equal(isInterviewMissed({ ...row, status: 'in_progress' }, start + 60 * 60 * 1000), false)
  assert.equal(isInterviewMissed({ ...row, status: 'completed' }, start + 60 * 60 * 1000), false)
  assert.equal(isInterviewMissed({ status: 'scheduled' }, start), false)
  assert.equal(isInterviewMissed(null), false)
})
