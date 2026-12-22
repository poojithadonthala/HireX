import React, { useCallback, useEffect, useRef, useState } from 'react'
import { ChevronRight, FileSearch, Gauge, Mic, MicOff, RefreshCw, Target, Volume2 } from 'lucide-react'
import { apiFetch, JD_LIMIT_BYTES, RESUME_LIMIT_BYTES, fileProblem, readJson, shownError } from './apiClient'
import useRetryWhenBack from './useRetryWhenBack'

// Student self-service tools: placement readiness, resume vs any job description, and practice AI interviews.

function useStudentToolsApi({ apiBase, token, onUnauthorized }) {
  return useCallback(async (path, options = {}) => {
    const response = await apiFetch({ base: apiBase, path: `/api/student-tools${path}`, token, options, onUnauthorized })
    return readJson(response, { signedIn: true })
  }, [apiBase, token, onUnauthorized])
}

const outOf100 = value => (value === null || value === undefined ? '—' : `${Math.round(value)}/100`)

const SCORE_LABELS = {
  required: 'Required skills',
  optional: 'Preferred skills',
  semantic_relevance: 'Job description relevance',
  experience: 'Experience',
  projects: 'Projects',
  certifications: 'Certifications',
  resume_quality: 'Resume quality',
  technical_expression: 'Technical expression',
}

const FOCUS_LABELS = { technical: 'Technical', hr: 'HR and behavioural', mixed: 'Mixed' }

function Alert({ tone = 'error', children }) {
  if (!children) return null
  return <p className={`hx-alert is-${tone}`} role={tone === 'error' ? 'alert' : 'status'}>{children}</p>
}

// ------------------------------------------------------------------ placement readiness

export function ReadinessCard({ token, apiBase, onUnauthorized, onNavigate }) {
  const request = useStudentToolsApi({ apiBase, token, onUnauthorized })
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const load = useCallback(() => {
    setError('')
    return request('/readiness').then(setData).catch(err => setError(err.message))
  }, [request])
  useEffect(() => { load() }, [load])
  useRetryWhenBack(!data && Boolean(error), load)
  return <section className="panel hx-readiness" aria-labelledby="hx-readiness-title">
    <div className="hx-readiness-head">
      <span className="hx-tool-icon"><Gauge size={22} aria-hidden="true" /></span>
      <div>
        <p className="eyebrow">PLACEMENT READINESS</p>
        <h2 id="hx-readiness-title">{data ? (data.score === null ? 'Not enough results yet' : `${data.score}/100 estimated readiness`) : 'Placement readiness'}</h2>
        {data && <p className="muted">Based on {data.coverage} of 3 areas with results. {data.note}</p>}
        {!data && !error && <p className="muted" role="status">Loading your results…</p>}
        {!data && error && <p className="muted" role="alert">Your readiness could not be loaded. <button type="button" className="text-button" onClick={load}>Try again</button></p>}
      </div>
    </div>
    {data && <>
      <div className="hx-readiness-areas">
        {data.areas.map(area => <div key={area.key} className={area.value === null ? 'is-empty' : area.value >= data.strong_threshold ? 'is-strong' : 'is-weak'}>
          <span>{area.label}</span>
          <strong>{outOf100(area.value)}</strong>
          <small>{area.value === null ? 'No results yet' : `${area.results} result${area.results === 1 ? '' : 's'}`}</small>
        </div>)}
      </div>
      <div className="hx-readiness-tips">
        <h3>What to do next</h3>
        <ul>
          {data.tips.map(tip => <li key={tip.area + tip.text}>
            <span>{tip.text}</span>
            {tip.page && onNavigate && <button type="button" className="text-button" onClick={() => onNavigate(tip.page)}>Open <ChevronRight size={14} aria-hidden="true" /></button>}
          </li>)}
        </ul>
      </div>
    </>}
  </section>
}

// ------------------------------------------------------------------ resume vs any job description

function SkillChips({ rows, emptyText }) {
  if (!rows.length) return <p className="muted">{emptyText}</p>
  return <div className="skill-wrap">
    {rows.map(row => <span key={row.skill} className={`skill hx-skill ${row.exact_match ? 'is-found' : row.matched ? 'is-related' : 'is-missing'}`}
      title={row.reason || ''}>
      {row.skill}<span className="hx-sr-only">{row.exact_match ? ' (found)' : row.matched ? ' (related evidence only)' : ' (not found)'}</span>
    </span>)}
  </div>
}

export function JobMatch({ token, apiBase, onUnauthorized, applications, onPractice }) {
  const request = useStudentToolsApi({ apiBase, token, onUnauthorized })
  const withResume = (applications || []).filter(item => item.has_resume)
  const [form, setForm] = useState({ title: '', description: '', resume: '', required: '', preferred: '' })
  const [jdFile, setJdFile] = useState(null)
  const [resumeFile, setResumeFile] = useState(null)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [skillsOpen, setSkillsOpen] = useState(false)
  const jdInput = useRef(null)
  const set = (key, value) => setForm(current => ({ ...current, [key]: value }))
  const resumeChoice = form.resume || (withResume[0] ? String(withResume[0].id) : 'upload')
  const ready = form.title.trim().length >= 2 && (jdFile || form.description.trim().length >= 50) && (resumeChoice !== 'upload' || resumeFile)

  async function submit(event) {
    event.preventDefault()
    if (!ready || busy) return
    const problem = fileProblem(resumeChoice === 'upload' ? resumeFile : null, { types: ['.pdf', '.docx'], limit: RESUME_LIMIT_BYTES, label: 'Resume' })
      || fileProblem(jdFile, { types: ['.pdf', '.docx', '.txt'], limit: JD_LIMIT_BYTES, label: 'Job description file' })
    if (problem) { setError(problem); return }
    const body = new FormData()
    body.append('title', form.title.trim())
    if (jdFile) body.append('jd_file', jdFile)
    else body.append('description', form.description)
    if (resumeChoice === 'upload') body.append('resume_file', resumeFile)
    else body.append('application_id', resumeChoice)
    body.append('required_skills', form.required)
    body.append('preferred_skills', form.preferred)
    setBusy(true); setError('')
    try {
      const data = await request('/job-match', { method: 'POST', body })
      setResult(data)
      setForm(current => ({ ...current, required: data.criteria.required.join(', '), preferred: data.criteria.preferred.join(', ') }))
    } catch (err) {
      setError(err.message)
      if (/skills/i.test(err.message)) setSkillsOpen(true)
    } finally {
      setBusy(false)
    }
  }

  const required = result?.required_skills || []
  const preferred = result?.preferred_skills || []
  const missingPreferred = preferred.filter(row => !row.matched).map(row => row.skill)
  return <section className="panel hx-job-match" aria-labelledby="hx-job-match-title">
    <div className="panel-head">
      <div>
        <p className="eyebrow">ANY JOB DESCRIPTION</p>
        <h2 id="hx-job-match-title">Check your resume against a job description</h2>
        <p className="muted">Paste or upload a job posting from anywhere. HireX runs the same resume analysis it uses for applications. Results are shown only to you and are not saved.</p>
      </div>
      <span className="hx-tool-icon"><FileSearch size={22} aria-hidden="true" /></span>
    </div>
    <form className="hx-tool-form" onSubmit={submit}>
      <div className="hx-form-grid">
        <label>Job title
          <input value={form.title} maxLength={150} onChange={event => set('title', event.target.value)} placeholder="For example, Backend Developer" required />
        </label>
        <label>Resume to compare
          <select value={resumeChoice} onChange={event => { set('resume', event.target.value); setResumeFile(null) }}>
            {withResume.map(item => <option key={item.id} value={item.id}>Resume for {item.job_title}</option>)}
            <option value="upload">Upload a different resume…</option>
          </select>
        </label>
      </div>
      {resumeChoice === 'upload' && <label>Resume file (PDF or DOCX, up to 8 MB)
        <input type="file" accept=".pdf,.docx" onChange={event => setResumeFile(event.target.files?.[0] || null)} />
      </label>}
      <label>Job description
        <textarea rows={6} maxLength={50000} value={form.description} disabled={Boolean(jdFile)}
          placeholder={jdFile ? 'Using the uploaded file instead.' : 'Paste the full job description (at least 50 characters).'}
          onChange={event => set('description', event.target.value)} />
      </label>
      <div className="hx-file-row">
        <label>Or upload it (PDF, DOCX or TXT, up to 5 MB)
          <input ref={jdInput} type="file" accept=".pdf,.docx,.txt" onChange={event => setJdFile(event.target.files?.[0] || null)} />
        </label>
        {jdFile && <button type="button" className="secondary" onClick={() => { setJdFile(null); if (jdInput.current) jdInput.current.value = '' }}>Use pasted text instead</button>}
      </div>
      <details className="hx-skill-details" open={skillsOpen} onToggle={event => setSkillsOpen(event.currentTarget.open)}>
        <summary>Skills to check {form.required || form.preferred ? '(edit)' : '(optional)'}</summary>
        <p className="muted">Leave these empty to let HireX find skills in the description. Separate skills with commas.</p>
        <div className="hx-form-grid">
          <label>Required skills<textarea rows={2} value={form.required} onChange={event => set('required', event.target.value)} /></label>
          <label>Preferred skills<textarea rows={2} value={form.preferred} onChange={event => set('preferred', event.target.value)} /></label>
        </div>
      </details>
      <div className="hx-tool-actions">
        <button type="submit" className="primary" disabled={!ready || busy}>{busy ? 'Comparing… this takes a few seconds' : result ? 'Compare again' : 'Compare'}</button>
        {!ready && !busy && <small className="muted">Add a job title, a job description and a resume to compare.</small>}
      </div>
    </form>
    <Alert>{shownError(error)}</Alert>
    {result && <div className="hx-match-result" aria-live="polite">
      <div className="hx-match-score">
        <strong>{result.score}<small>/100</small></strong>
        <div>
          <b>Resume match for {result.title}</b>
          <p className="muted">Compared with {result.resume_source.label}. Skills were {result.criteria.source === 'detected' ? 'found in the description' : 'entered by you'}. This is guidance, not a hiring decision.</p>
        </div>
      </div>
      <div className="hx-match-columns">
        <div>
          <h3>Required skills</h3>
          <SkillChips rows={required} emptyText="No required skills were set." />
          <h3>Preferred skills</h3>
          <SkillChips rows={preferred} emptyText="No preferred skills were set." />
          <p className="hx-chip-legend muted"><span className="hx-dot is-found" /> found <span className="hx-dot is-related" /> related evidence only <span className="hx-dot is-missing" /> not found</p>
        </div>
        <div className="hx-score-bars">
          <h3>Score breakdown</h3>
          {Object.entries(result.scores).map(([key, value]) => <div key={key} className="hx-score-bar">
            <span>{SCORE_LABELS[key] || key}{result.weights?.[key] ? ` · ${result.weights[key]}%` : ''}</span>
            <span className="hx-bar" aria-hidden="true"><i style={{ width: `${Math.max(0, Math.min(100, value))}%` }} /></span>
            <b>{value}</b>
          </div>)}
        </div>
      </div>
      {(result.recommendations.length > 0 || missingPreferred.length > 0) && <div>
        <h3>How to improve your resume for this role</h3>
        <ul className="hx-tool-list">
          {result.recommendations.map(item => <li key={item.recommendation}><b>{item.category}:</b> {item.recommendation}</li>)}
          {missingPreferred.length > 0 && <li><b>Preferred skills:</b> this role also asks for {missingPreferred.join(', ')}. If you have used {missingPreferred.length === 1 ? 'it' : 'any of them'}, name {missingPreferred.length === 1 ? 'it' : 'them'} in a project or experience bullet. Do not add skills you have not used.</li>}
        </ul>
      </div>}
      {result.recommendations.length === 0 && missingPreferred.length === 0 && <p className="muted">No changes suggested: your resume shows evidence for every skill checked.</p>}
      {result.strengths.length > 0 && <div>
        <h3>What already matches</h3>
        <ul className="hx-tool-list">{result.strengths.map(item => <li key={item}>{item}</li>)}</ul>
      </div>}
      {onPractice && <button type="button" className="secondary hx-practice-link" onClick={() => onPractice({
        title: result.title,
        job_description: result.description_excerpt || '',
        skills: [...result.criteria.required, ...result.criteria.preferred].slice(0, 25),
        resume_application_id: result.resume_source.type === 'application' ? result.resume_source.application_id : null,
      })}><Target size={16} aria-hidden="true" /> Practise an interview for this job</button>}
    </div>}
  </section>
}

// ------------------------------------------------------------------ practice AI interviews

const blankSetup = { source: 'any', title: '', focus: 'mixed', difficulty: 'medium', question_count: 5, job_description: '', skills: '', resume_application_id: '' }

function Feedback({ evaluation }) {
  if (!evaluation) return null
  return <div className="hx-feedback">
    <div className="hx-feedback-head">
      <b>{evaluation.score === null || evaluation.score === undefined ? 'Not scored' : `${evaluation.score}/100`}</b>
    </div>
    {(evaluation.score === null || evaluation.score === undefined) && <p className="muted">There was not enough detail in this answer to score it. Try adding a concrete example.</p>}
    {evaluation.strengths?.length > 0 && <><h4>What worked</h4><ul>{evaluation.strengths.map(item => <li key={item}>{item}</li>)}</ul></>}
    {evaluation.improvements?.length > 0 && <><h4>To improve</h4><ul>{evaluation.improvements.map(item => <li key={item}>{item}</li>)}</ul></>}
    {evaluation.follow_up_needed && evaluation.follow_up_reason && <p className="muted">Follow-up worth preparing: {evaluation.follow_up_reason}</p>}
  </div>
}

/** One expandable block per question with the student's own answer and its feedback. Used by practice and real interviews. */
function AnswerReviews({ turns }) {
  return turns.map(turn => <details key={turn.id} className="hx-answer-review">
    <summary>Q{turn.sequence} · {turn.competency} · {turn.answer ? turn.evaluation?.score ?? 'not scored' : 'not answered'}</summary>
    <p><b>{turn.question}</b></p>
    <p className="hx-answer-text">{turn.answer || 'You did not answer this question.'}</p>
    {turn.answer && !turn.evaluation && <p className="muted">There is no feedback for this answer. The answer itself is saved.</p>}
    <Feedback evaluation={turn.evaluation} />
  </details>)
}

/** The student's own view of a completed AI interview. Recruiter notes, the recording and context events are not part of it. */
export function InterviewReport({ interview, onClose }) {
  // Why the AI interviewer wanted a follow-up is meant for the recruiter, so it is left out here.
  const turns = (interview.turns || []).map(turn => ({ ...turn, evaluation: turn.evaluation && { ...turn.evaluation, follow_up_needed: false } }))
  const scores = turns.map(turn => turn.evaluation?.score).filter(Number.isFinite)
  const average = scores.length ? Math.round(scores.reduce((sum, score) => sum + score, 0) / scores.length) : null
  const answered = turns.filter(turn => turn.answer).length
  return <section className="panel interview-report" aria-label="Your interview report">
    <div className="panel-head">
      <div>
        <p className="eyebrow">YOUR INTERVIEW REPORT</p>
        <h2>{interview.job_title}</h2>
        <p className="muted">{interview.interview_type === 'hr' ? 'HR' : 'Technical'} interview · {new Date(interview.completed_at || interview.scheduled_at).toLocaleString()}</p>
      </div>
      <button type="button" className="secondary" onClick={onClose}>Back to my interviews</button>
    </div>
    <div className="hx-practice-report">
      <div className="hx-match-score">
        <strong>{average ?? '—'}{average !== null && <small>/100</small>}</strong>
        <div>
          <b>{average === null ? 'No scored answers' : 'Average answer score'}</b>
          <p className="muted">{answered} of {turns.length} question{turns.length === 1 ? '' : 's'} answered. This is AI feedback on your answers; the recruiter reviews the interview.</p>
        </div>
      </div>
      <h3>Your answers</h3>
      {turns.length ? <AnswerReviews turns={turns} /> : <p className="muted">No questions were asked in this interview.</p>}
    </div>
  </section>
}

function PracticeReport({ practice, onClose }) {
  const summary = practice.summary || {}
  return <div className="hx-practice-report">
    <div className="hx-match-score">
      <strong>{summary.overall_score ?? '—'}<small>/100</small></strong>
      <div>
        <b>{practice.title}</b>
        <p className="muted">{FOCUS_LABELS[practice.focus]} · {practice.difficulty} · {summary.answered || 0} of {practice.question_count} answered{summary.not_scored ? ` · ${summary.not_scored} not scored` : ''}. Practice results are private to you.</p>
      </div>
    </div>
    {summary.competencies?.length > 0 && <div className="hx-score-bars">
      <h3>By topic</h3>
      {summary.competencies.map(item => <div key={item.name} className="hx-score-bar">
        <span>{item.name} · {item.answers} answer{item.answers === 1 ? '' : 's'}</span>
        <span className="hx-bar" aria-hidden="true"><i style={{ width: `${item.average_score}%` }} /></span>
        <b>{item.average_score}</b>
      </div>)}
    </div>}
    <div className="hx-match-columns">
      <div><h3>Strengths</h3>{summary.strengths?.length ? <ul className="hx-tool-list">{summary.strengths.map(item => <li key={item}>{item}</li>)}</ul> : <p className="muted">None recorded.</p>}</div>
      <div><h3>Work on next</h3>{summary.improvements?.length ? <ul className="hx-tool-list">{summary.improvements.map(item => <li key={item}>{item}</li>)}</ul> : <p className="muted">None recorded.</p>}</div>
    </div>
    <h3>Your answers</h3>
    <AnswerReviews turns={(practice.turns || []).filter(turn => turn.answer)} />
    <button type="button" className="secondary" onClick={onClose}>Back to practice</button>
  </div>
}

export function PracticeInterviews({ token, apiBase, onUnauthorized, applications, jobs, seed, onSeedUsed }) {
  const request = useStudentToolsApi({ apiBase, token, onUnauthorized })
  const [overview, setOverview] = useState(null)
  const [setup, setSetup] = useState(blankSetup)
  const [practice, setPractice] = useState(null)
  const [question, setQuestion] = useState(null)
  const [answer, setAnswer] = useState('')
  const [feedback, setFeedback] = useState(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [listening, setListening] = useState(false)
  const recognition = useRef(null)
  const section = useRef(null)
  const withResume = (applications || []).filter(item => item.has_resume)
  const canSpeak = typeof window !== 'undefined' && 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window
  const Recognition = typeof window !== 'undefined' ? (window.SpeechRecognition || window.webkitSpeechRecognition) : null

  const load = useCallback(() => request('/practice-interviews').then(setOverview).catch(err => setError(err.message)), [request])
  useEffect(() => { load() }, [load])
  useRetryWhenBack(!overview && Boolean(error), () => { setError(''); load() })
  useEffect(() => () => { recognition.current?.stop(); if (canSpeak) window.speechSynthesis.cancel() }, [canSpeak])
  useEffect(() => {
    if (!seed) return
    setSetup({ ...blankSetup, title: seed.title || '', job_description: seed.job_description || '', skills: (seed.skills || []).join(', '),
      resume_application_id: seed.resume_application_id ? String(seed.resume_application_id) : '' })
    setPractice(null); setQuestion(null); setFeedback(null)
    section.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    onSeedUsed?.()
  }, [seed, onSeedUsed])

  const set = (key, value) => setSetup(current => ({ ...current, [key]: value }))
  function chooseSource(value) {
    if (value === 'any') { setSetup(current => ({ ...current, source: 'any' })); return }
    const application = (applications || []).find(item => String(item.id) === value)
    const job = (jobs || []).find(item => item.id === application?.job_id)
    const skills = [...(job?.required_skills || []), ...(job?.optional_skills || [])]
    setSetup(current => ({ ...current, source: value, title: application?.job_title || current.title, job_description: job?.description || '',
      skills: skills.join(', '), resume_application_id: application?.has_resume ? String(application.id) : '' }))
  }

  async function run(label, action) {
    setBusy(label); setError('')
    try { return await action() } catch (err) { setError(err.message); return null } finally { setBusy('') }
  }

  async function nextQuestion(current = practice) {
    const next = await run('question', () => request(`/practice-interviews/${current.id}/question`, { method: 'POST' }))
    if (next) { setQuestion(next); setAnswer(''); setFeedback(null) }
  }

  async function start(event) {
    event.preventDefault()
    const created = await run('start', () => request('/practice-interviews', { method: 'POST', body: JSON.stringify({
      title: setup.title.trim(), focus: setup.focus, difficulty: setup.difficulty, question_count: Number(setup.question_count),
      job_description: setup.job_description, skills: setup.skills.split(',').map(item => item.trim()).filter(Boolean),
      resume_application_id: setup.resume_application_id ? Number(setup.resume_application_id) : null,
    }) }))
    if (created) { setPractice(created); load(); await nextQuestion(created) }
  }

  async function open(row) {
    const detail = await run('open', () => request(`/practice-interviews/${row.id}`))
    if (!detail) return
    setPractice(detail); setFeedback(null)
    if (detail.status === 'in_progress') {
      const pending = (detail.turns || []).find(turn => !turn.answer)
      if (pending) { setQuestion({ ...pending, number: pending.sequence, total: detail.question_count }); setAnswer('') }
      else if ((detail.turns || []).length < detail.question_count) await nextQuestion(detail)
      else setQuestion(null)
    }
  }

  async function submitAnswer(event) {
    event.preventDefault()
    stopListening()
    const saved = await run('answer', () => request(`/practice-interviews/${practice.id}/answer`, { method: 'POST', body: JSON.stringify({ question_id: question.id, answer: answer.trim() }) }))
    if (saved) {
      setFeedback(saved)
      setPractice(current => ({ ...current, answered: saved.answered }))
      // Keep the "Your practice sessions" list in step with the open session.
      setOverview(current => current ? { ...current, interviews: (current.interviews || []).map(row => row.id === practice.id ? { ...row, answered: saved.answered } : row) } : current)
    }
  }

  async function finish(endpoint) {
    stopListening()
    const done = await run(endpoint, () => request(`/practice-interviews/${practice.id}/${endpoint}`, { method: 'POST' }))
    if (done) { setPractice(endpoint === 'complete' ? done : null); setQuestion(null); setFeedback(null); load() }
  }

  function speak() {
    if (!canSpeak || !question) return
    window.speechSynthesis.cancel()
    const utterance = new window.SpeechSynthesisUtterance(question.question)
    utterance.rate = 0.96
    window.speechSynthesis.speak(utterance)
  }

  function stopListening() { recognition.current?.stop(); recognition.current = null; setListening(false) }
  function toggleDictation() {
    if (listening) { stopListening(); return }
    if (!Recognition) { setError('Dictation is not available in this browser. Type your answer instead.'); return }
    const instance = new Recognition()
    instance.lang = navigator.language || 'en-US'
    instance.continuous = true
    instance.onresult = event => {
      let text = ''
      for (let i = event.resultIndex; i < event.results.length; i += 1) if (event.results[i].isFinal) text += event.results[i][0].transcript
      if (text) setAnswer(current => `${current}${current && !current.endsWith(' ') ? ' ' : ''}${text.trim()}`.slice(0, 5000))
    }
    instance.onerror = () => stopListening()
    instance.onend = () => setListening(false)
    recognition.current = instance
    instance.start()
    setListening(true)
  }

  const active = practice?.status === 'in_progress'
  const answered = practice?.answered || 0
  const allAnswered = active && answered >= practice.question_count
  const savedForThisQuestion = feedback && feedback.question_id === question?.id
  const inProgress = overview?.interviews?.find(row => row.status === 'in_progress')

  return <section ref={section} className="panel hx-practice" aria-labelledby="hx-practice-title">
    <div className="panel-head">
      <div>
        <p className="eyebrow">PRACTISE ON YOUR OWN</p>
        <h2 id="hx-practice-title">Practice AI interview</h2>
        <p className="muted">Answer AI-generated questions and get feedback on each answer. Practice sessions are private: recruiters don't see them, and there is no camera or recording.</p>
      </div>
      <span className="hx-tool-icon"><Target size={22} aria-hidden="true" /></span>
    </div>
    <Alert>{shownError(error)}</Alert>
    {overview && !overview.ai_ready && <Alert tone="info">Practice interviews need the AI provider, which is not set up on this server yet. Ask your administrator to configure it.</Alert>}

    {practice?.status === 'completed' && <PracticeReport practice={practice} onClose={() => setPractice(null)} />}
    {practice?.status === 'ended' && <div className="hx-practice-report">
      <p className="muted">You ended "{practice.title}" without a report, so it has no score.</p>
      <button type="button" className="secondary" onClick={() => setPractice(null)}>Back to practice</button>
    </div>}

    {active && <div className="hx-practice-room">
      <div className="hx-practice-progress">
        <b>{practice.title}</b>
        <span className="muted">{FOCUS_LABELS[practice.focus]} · {practice.difficulty} · {answered} of {practice.question_count} answered</span>
        <span className="hx-bar" aria-hidden="true"><i style={{ width: `${(answered / practice.question_count) * 100}%` }} /></span>
      </div>
      {question && !allAnswered && <form onSubmit={submitAnswer} className="hx-practice-question">
        <p className="eyebrow">QUESTION {question.number || question.sequence} OF {practice.question_count} · {question.competency}</p>
        <p className="hx-question-text">{question.question}</p>
        {canSpeak && <button type="button" className="text-button" onClick={speak}><Volume2 size={15} aria-hidden="true" /> Read aloud</button>}
        <label>Your answer
          <textarea rows={7} maxLength={5000} value={answer} readOnly={Boolean(savedForThisQuestion)} onChange={event => setAnswer(event.target.value)}
            placeholder="Answer as you would in an interview. Concrete examples score better." />
        </label>
        <small className="muted">{answer.length}/5000 characters</small>
        {!savedForThisQuestion && <div className="hx-tool-actions">
          <button type="submit" className="primary" disabled={!answer.trim() || Boolean(busy)}>{busy === 'answer' ? 'Getting feedback…' : 'Submit answer'}</button>
          {Recognition && <button type="button" className="secondary" onClick={toggleDictation} aria-pressed={listening}>
            {listening ? <><MicOff size={15} aria-hidden="true" /> Stop dictation</> : <><Mic size={15} aria-hidden="true" /> Dictate</>}
          </button>}
          {error && answer.trim() && <span className="muted">Your answer is saved. Submit again to retry the feedback.</span>}
        </div>}
      </form>}
      {savedForThisQuestion && <Feedback evaluation={feedback.evaluation} />}
      {busy === 'question' && <p className="muted" role="status">Preparing the next question…</p>}
      <div className="hx-tool-actions">
        {savedForThisQuestion && !feedback.all_answered && <button type="button" className="primary" disabled={Boolean(busy)} onClick={() => nextQuestion()}>Next question <ChevronRight size={15} aria-hidden="true" /></button>}
        {!question && !allAnswered && !busy && <button type="button" className="primary" onClick={() => nextQuestion()}><RefreshCw size={15} aria-hidden="true" /> Get a question</button>}
        {answered > 0 && <button type="button" className={allAnswered || feedback?.all_answered ? 'primary' : 'secondary'} disabled={Boolean(busy)} onClick={() => finish('complete')}>
          {allAnswered || feedback?.all_answered ? 'Finish and see report' : 'Finish early and see report'}
        </button>}
        <button type="button" className="text-button" disabled={Boolean(busy)} onClick={() => finish('end')}>End without a report</button>
      </div>
    </div>}

    {!practice && <form className="hx-tool-form" onSubmit={start}>
      {inProgress && <p className="hx-alert is-info">You have a practice interview in progress. <button type="button" className="text-button" onClick={() => open(inProgress)}>Continue it</button></p>}
      <div className="hx-form-grid">
        <label>Practise for
          <select value={setup.source} onChange={event => chooseSource(event.target.value)}>
            <option value="any">Any role or topic</option>
            {(applications || []).map(item => <option key={item.id} value={item.id}>{item.job_title} (your application)</option>)}
          </select>
        </label>
        <label>Role or topic
          <input value={setup.title} minLength={3} maxLength={150} required onChange={event => set('title', event.target.value)} placeholder="For example, Data Analyst" />
        </label>
        <label>Focus
          <select value={setup.focus} onChange={event => set('focus', event.target.value)}>
            <option value="mixed">Mixed technical and HR</option>
            <option value="technical">Technical</option>
            <option value="hr">HR and behavioural</option>
          </select>
        </label>
        <label>Difficulty
          <select value={setup.difficulty} onChange={event => set('difficulty', event.target.value)}>
            <option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option>
          </select>
        </label>
        <label>Questions
          <select value={setup.question_count} onChange={event => set('question_count', event.target.value)}>
            {[3, 5, 7, 10].map(count => <option key={count} value={count}>{count}</option>)}
          </select>
        </label>
        <label>Use my resume
          <select value={setup.resume_application_id} onChange={event => set('resume_application_id', event.target.value)}>
            <option value="">Don't use a resume</option>
            {withResume.map(item => <option key={item.id} value={item.id}>Resume for {item.job_title}</option>)}
          </select>
        </label>
      </div>
      <label>Skills to cover (optional, comma separated)
        <input value={setup.skills} onChange={event => set('skills', event.target.value)} placeholder="SQL, Python, teamwork" />
      </label>
      <label>Job description (optional)
        <textarea rows={4} maxLength={50000} value={setup.job_description} onChange={event => set('job_description', event.target.value)} placeholder="Paste a job description to get questions for that role." />
      </label>
      <div className="hx-tool-actions">
        <button type="submit" className="primary" disabled={Boolean(busy) || !overview?.ai_ready || !overview?.remaining_today || setup.title.trim().length < 3 || Boolean(inProgress)}>
          {busy === 'start' ? 'Starting…' : 'Start practice interview'}
        </button>
        {overview && <small className="muted">{overview.remaining_today} of {overview.daily_limit} practice interviews left in the next 24 hours.</small>}
      </div>
    </form>}

    {overview?.interviews?.length > 0 && <div className="hx-practice-history">
      <h3>Your practice sessions</h3>
      {overview.interviews.map(row => <button type="button" key={row.id} className="hx-history-row" disabled={Boolean(busy)} onClick={() => open(row)}>
        <span><b>{row.title}</b><small>{FOCUS_LABELS[row.focus]} · {row.difficulty} · {new Date(row.created_at).toLocaleDateString()} · {row.answered} of {row.question_count} answered</small></span>
        <span className={`badge ${row.status === 'completed' ? 'green' : row.status === 'in_progress' ? 'blue' : 'amber'}`}>{row.status === 'in_progress' ? 'in progress' : row.status}</span>
        <b className="hx-history-score">{row.overall_score === null || row.overall_score === undefined ? '—' : `${row.overall_score}/100`}</b>
      </button>)}
    </div>}
  </section>
}
