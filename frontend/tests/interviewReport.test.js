import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const interview = {
  job_title: 'Backend Developer', interview_type: 'technical', scheduled_at: '2026-12-22T05:30:00Z', completed_at: '2026-12-22T05:40:00Z',
  video_available: true, review_notes: 'Private recruiter note', tab_events: [{ event_type: 'page_hidden' }],
  turns: [
    { id: 't1', sequence: 1, competency: 'SQL', question: 'How do you index a table?', answer: 'With the query in mind',
      evaluation: { score: 70, strengths: ['Clear structure'], improvements: ['Add an example'], follow_up_needed: true, follow_up_reason: 'Vague on trade-offs', human_review: true } },
    { id: 't2', sequence: 2, competency: 'APIs', question: 'Design an endpoint', answer: 'POST /orders', evaluation: null },
    { id: 't3', sequence: 3, competency: 'Teamwork', question: 'Tell me about a conflict', answer: null, evaluation: null },
  ],
}

test('a student sees their own answers and feedback, and nothing meant for the recruiter', async () => {
  const cacheDir = mkdtempSync(join(tmpdir(), 'hirex-report-test-'))
  const vite = await createServer({ cacheDir, appType: 'custom', logLevel: 'error', optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, hmr: false, ws: false, watch: null } })
  try {
    const { InterviewReport } = await vite.ssrLoadModule('/src/StudentTools.jsx')
    const html = value => renderToStaticMarkup(React.createElement(InterviewReport, { interview: value, onClose() {} }))
    const page = html(interview)
    for (const text of ['Backend Developer', '2 of 3 questions answered', '70<small>/100', 'With the query in mind', 'Clear structure', 'Add an example',
      'There is no feedback for this answer', 'You did not answer this question', 'Back to my interviews']) assert.ok(page.includes(text), text)
    for (const text of ['Private recruiter note', 'Vague on trade-offs', 'recording', 'Human review']) assert.ok(!page.includes(text), text)
    assert.ok(html({ ...interview, turns: [] }).includes('No questions were asked in this interview'))
  } finally {
    await vite.close()
    rmSync(cacheDir, { recursive: true, force: true })
  }
})
