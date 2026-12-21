import test from 'node:test'
import assert from 'node:assert/strict'
import {
  SERVER_UNREACHABLE, apiFetch, clampPickerMonth, describeMediaError, fileProblem, filterApplications, filterRangeProblem,
  isAnswered, pageMessageStep, pickerMonthAllowed, shownError, submitConfirmText,
} from '../src/apiClient.js'
import { pageFromHash, routeFor } from '../src/routes.js'

test('applications filter by status as well as by name, email and register number', () => {
  const rows = [
    { student_name: 'Asha Rao', student_email: 'asha@example.test', register_number: 'R-1', job_title: 'Analyst', score: 81, qualification_status: 'QUALIFIED' },
    { student_name: 'Ravi Kumar', student_email: 'ravi@example.test', register_number: 'R-2', job_title: 'Analyst', score: null },
    { student_name: 'Meera Das', student_email: 'meera@example.test', register_number: 'R-3', job_title: 'Designer', score: 40, qualification_status: 'NOT QUALIFIED', decision: 'rejected' },
  ]
  assert.deepEqual(filterApplications(rows, '', 'qualified').map(row => row.student_name), ['Asha Rao'])
  assert.deepEqual(filterApplications(rows, '', 'awaiting').map(row => row.student_name), ['Ravi Kumar'])
  assert.deepEqual(filterApplications(rows, '', 'rejected').map(row => row.student_name), ['Meera Das'])
  assert.deepEqual(filterApplications(rows, 'r-2').map(row => row.student_name), ['Ravi Kumar'])
  assert.deepEqual(filterApplications(rows, 'meera@').map(row => row.student_name), ['Meera Das'])
  assert.equal(filterApplications(rows, 'analyst', 'rejected').length, 0)
})

test('filter ranges must run from low to high', () => {
  assert.equal(filterRangeProblem({ min_score: '80', max_score: '20' }), 'Minimum score cannot be higher than the maximum score.')
  assert.equal(filterRangeProblem({ date_from: '2026-05-02', date_to: '2026-05-01' }), 'From date cannot be after the To date.')
  assert.equal(filterRangeProblem({ min_score: '20', max_score: '20', date_from: '2026-05-01', date_to: '2026-05-01' }), '')
  assert.equal(filterRangeProblem({ min_score: '0', max_score: '' }), '')
})

test('a test answer counts only when it holds something', () => {
  for (const empty of [null, undefined, '', '   ', [], { language: 'python', source: '' }, { language: 'python', source: '  ' }]) assert.equal(isAnswered(empty), false)
  for (const filled of ['B', ['A', 'C'], { language: 'python', source: 'print(1)' }, 0]) assert.equal(isAnswered(filled), true)
})

test('the submit confirmation names unanswered and marked questions', () => {
  const attempt = { questions: [{ answer: 'A' }, { answer: null }, { answer: { language: 'python', source: '' }, marked_for_review: true }] }
  assert.match(submitConfirmText(attempt), /^You have 2 unanswered questions and 1 question marked for review\./)
  assert.match(submitConfirmText({ questions: [{ answer: 'A' }] }), /^All questions are answered\./)
  assert.match(submitConfirmText({ adaptive: true, questions: [{ answer: null }] }), /^Submit this assessment now\?/)
})

test('camera errors become plain advice', () => {
  assert.match(describeMediaError({ name: 'NotAllowedError', message: 'Permission denied' }), /blocked for this site/)
  assert.match(describeMediaError({ name: 'NotFoundError' }), /No camera or microphone was found/)
  assert.match(describeMediaError({ name: 'NotReadableError' }), /in use by another app/)
  assert.equal(describeMediaError({ name: 'Other', message: 'Odd failure' }), 'Odd failure')
  assert.equal(describeMediaError(null), 'The camera or microphone could not start.')
})

test('files are checked for type and size before upload', () => {
  const rules = { types: ['.pdf', '.docx'], limit: 8 * 1024 * 1024, label: 'Resume' }
  assert.equal(fileProblem({ name: 'cv.PDF', size: 1000 }, rules), '')
  assert.equal(fileProblem({ name: 'cv.txt', size: 1000 }, rules), 'Resume must be a PDF or DOCX file.')
  assert.match(fileProblem({ name: 'cv.pdf', size: 9 * 1024 * 1024 }, rules), /^Resume must be 8 MB or smaller \(this one is 9\.0 MB\)\.$/)
  assert.equal(fileProblem({ name: 'cv.docx', size: 0 }, rules), 'Resume is empty.')
  assert.equal(fileProblem(null, rules), '')
})

test('an unreachable server gives one readable message that sections leave to the banner', async () => {
  const events = []
  globalThis.window = { dispatchEvent: event => events.push(event.detail.reachable) }
  try {
    const failing = () => Promise.reject(new TypeError('Failed to fetch'))
    const originalWarn = console.warn
    console.warn = () => {}
    try {
      await assert.rejects(apiFetch({ path: '/api/jobs', fetchImpl: failing }), error => error.message === SERVER_UNREACHABLE && error.unreachable === true)
    } finally {
      console.warn = originalWarn
    }
    await apiFetch({ path: '/api/jobs', fetchImpl: async () => new Response('[]', { status: 200 }) })
    assert.deepEqual(events, [false, true])
  } finally {
    delete globalThis.window
  }
  assert.equal(shownError(SERVER_UNREACHABLE), '')
  assert.equal(shownError('Job not found'), 'Job not found')
})

test('page addresses round-trip for each role and refuse pages the role cannot open', () => {
  assert.equal(routeFor('admin', 'Job Roles'), '#/job-roles')
  assert.equal(routeFor('admin', 'Candidate Detail', 12), '#/students/12')
  assert.equal(routeFor('admin', 'Candidate Detail'), '')
  assert.deepEqual(pageFromHash('admin', '#/students/12'), { page: 'Candidate Detail', id: 12 })
  assert.deepEqual(pageFromHash('admin', '#/students'), { page: 'Candidates', id: null })
  assert.deepEqual(pageFromHash('student', '#/my-results'), { page: 'Final Analysis', id: null })
  assert.equal(pageFromHash('student', '#/job-roles'), null)
  assert.equal(pageFromHash('student', '#/students/3'), null)
  assert.equal(pageFromHash('admin', '#/students/abc'), null)
  assert.equal(pageFromHash('admin', ''), null)
  for (const role of ['admin', 'student']) {
    for (const page of ['Dashboard', 'AI Interviews', 'Profile', 'Final Analysis']) {
      assert.equal(pageFromHash(role, routeFor(role, page)).page, page)
    }
  }
})

test('the date picker never shows a month after its latest allowed date', () => {
  const max = new Date(2010, 11, 21) // date of birth limit: 21 Dec 2010
  const shown = date => [date.getFullYear(), date.getMonth(), date.getDate()]
  assert.deepEqual(shown(clampPickerMonth(new Date(2011, 0, 1), max)), [2010, 11, 1])
  assert.deepEqual(shown(clampPickerMonth(new Date(2026, 5, 14), max)), [2010, 11, 1])
  assert.deepEqual(shown(clampPickerMonth(new Date(2010, 11, 30), max)), [2010, 11, 1])
  assert.deepEqual(shown(clampPickerMonth(new Date(2009, 3, 9), max)), [2009, 3, 1])
  assert.deepEqual(shown(clampPickerMonth(new Date(2031, 1, 5), null)), [2031, 1, 1])
  assert.equal(pickerMonthAllowed(2010, 11, max), true)
  assert.equal(pickerMonthAllowed(2010, 12, max), false, 'month 12 is January of the next year: Next month is disabled')
  assert.equal(pickerMonthAllowed(2011, 0, max), false)
  assert.equal(pickerMonthAllowed(1990, 5, max), true)
  assert.equal(pickerMonthAllowed(2999, 0, null), true)
})

test('a page-wide message stays on its own page and is cleared when the user moves to another page', () => {
  const resumeError = 'Resume must be 8 MB or smaller (this one is 9.0 MB).'
  assert.deepEqual(pageMessageStep({ owner: 'Dashboard', page: 'Resume', message: resumeError, previousMessage: '' }), { owner: 'Resume', clear: false })
  assert.deepEqual(pageMessageStep({ owner: 'Resume', page: 'Resume', message: resumeError, previousMessage: resumeError }), { owner: 'Resume', clear: false })
  assert.deepEqual(pageMessageStep({ owner: 'Resume', page: 'AI Interviews', message: resumeError, previousMessage: resumeError }), { owner: 'Resume', clear: true })
  const applied = 'Application submitted. Upload your resume to start ATS screening.'
  assert.deepEqual(
    pageMessageStep({ owner: 'Available Jobs', page: 'My Applications', message: applied, previousMessage: '' }),
    { owner: 'My Applications', clear: false },
    'a message set together with a page change belongs to the new page',
  )
  assert.deepEqual(pageMessageStep({ owner: 'Resume', page: 'AI Interviews', message: '', previousMessage: resumeError }), { owner: 'Resume', clear: false })
  assert.deepEqual(pageMessageStep({ owner: 'Dashboard', page: 'Profile', message: '', previousMessage: '' }), { owner: 'Dashboard', clear: false })
})
