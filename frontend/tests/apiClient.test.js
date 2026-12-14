import test from 'node:test'
import assert from 'node:assert/strict'
import { apiFetch, buildApiUrl, filterApplications, isAnalysisStale } from '../src/apiClient.js'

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
