import React, { useState } from 'react'
import { Play, Plus, Trash2 } from 'lucide-react'

// Coding questions: the candidate's editor, the recruiter's question form and the review view.
// Code runs on the server's Judge0 code runner, never in this browser.

export const LANGUAGE_LABELS = { python: 'Python 3', javascript: 'JavaScript (Node.js)', cpp: 'C++', java: 'Java' }
export const blankTestCase = () => ({ input: '', expected_output: '', hidden: false })

/** A monospace textarea where Tab indents instead of leaving the field. */
function CodeArea({ value, onChange, label, rows = 16, disabled = false, ...props }) {
  const onKeyDown = event => {
    if (event.key !== 'Tab' || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return
    event.preventDefault()
    const { selectionStart, selectionEnd } = event.currentTarget
    const next = value.slice(0, selectionStart) + '    ' + value.slice(selectionEnd)
    onChange(next)
    window.requestAnimationFrame(() => { event.target.selectionStart = event.target.selectionEnd = selectionStart + 4 })
  }
  return <textarea className="hx-code-area" aria-label={label} spellCheck={false} autoCapitalize="off" autoCorrect="off" rows={rows}
    value={value} disabled={disabled} onChange={event => onChange(event.target.value)} onKeyDown={onKeyDown} {...props}/>
}

function TestResults({ outcome }) {
  if (!outcome) return null
  if (outcome.error) return <p className="hx-code-error" role="alert">{outcome.error}</p>
  return <div className="hx-test-results" role="status">
    <b>{outcome.passed} of {outcome.total} {outcome.total === 1 ? 'test' : 'tests'} passed</b>
    {(outcome.results || []).map(row => <div key={row.index} className={`hx-test-row ${row.passed ? 'is-pass' : 'is-fail'}`}>
      <span>{row.hidden ? `Hidden test ${row.index}` : `Test ${row.index}`} · {row.passed ? 'Passed' : row.status}</span>
      {!row.hidden && row.input !== undefined && <div className="hx-test-io">
        <div><small>Input</small><pre>{row.input || '(empty)'}</pre></div>
        <div><small>Expected</small><pre>{row.expected_output}</pre></div>
        <div><small>Your output</small><pre>{row.output || '(no output)'}</pre></div>
      </div>}
      {row.compile_output && <pre className="hx-code-stderr">{row.compile_output}</pre>}
      {row.error_output && <pre className="hx-code-stderr">{row.error_output}</pre>}
    </div>)}
  </div>
}

/** The candidate's answer area for a coding question. `onChange(answer)` saves; `onRun(language, source)` runs the sample tests. */
export function CodingAnswer({ question, onChange, onRun, codingAvailable = true }) {
  const coding = question.coding || {}
  const languages = coding.languages?.length ? coding.languages : ['python']
  const answer = question.answer && typeof question.answer === 'object' ? question.answer : null
  const language = answer?.language && languages.includes(answer.language) ? answer.language : languages[0]
  const source = answer ? answer.source ?? '' : coding.starter_code?.[language] ?? ''
  const [running, setRunning] = useState(false)
  const [outcome, setOutcome] = useState(null)

  const switchLanguage = next => {
    const untouched = !answer || answer.source === (coding.starter_code?.[language] ?? '')
    onChange({ language: next, source: untouched ? coding.starter_code?.[next] ?? '' : source })
    setOutcome(null)
  }
  const run = async () => {
    setRunning(true); setOutcome(null)
    try { setOutcome(await onRun(language, source)) } catch (error) { setOutcome({ error: error.message }) } finally { setRunning(false) }
  }

  return <div className="hx-coding" data-answer-area>
    {coding.sample_tests?.length > 0 && <div className="hx-samples">
      <b>Sample {coding.sample_tests.length === 1 ? 'test' : 'tests'}</b>
      {coding.sample_tests.map((test, index) => <div className="hx-test-io" key={index}>
        <div><small>Input</small><pre>{test.input || '(empty)'}</pre></div>
        <div><small>Expected output</small><pre>{test.expected_output}</pre></div>
      </div>)}
      <small className="muted">Your code is marked against {coding.test_count || coding.sample_tests.length} tests in total, including hidden ones. Read from standard input and print to standard output. Time limit: {coding.time_limit_seconds || 2} s per test.</small>
    </div>}
    <div className="hx-coding-bar">
      <label>Language<select value={language} onChange={event => switchLanguage(event.target.value)}>{languages.map(item => <option key={item} value={item}>{LANGUAGE_LABELS[item] || item}</option>)}</select></label>
      <button type="button" className="assessment-button secondary" disabled={running || !source.trim() || !codingAvailable} onClick={run} title={codingAvailable ? 'Run your code against the sample tests' : 'The code runner is not available right now'}>
        <Play size={14}/>{running ? 'Running…' : 'Run sample tests'}
      </button>
    </div>
    <CodeArea label="Your code" value={source} onChange={next => { onChange({ language, source: next }); setOutcome(null) }}/>
    <small className="muted">Answers save automatically. Running the samples doesn't submit or mark anything; your final code is marked when you submit the test.</small>
    <TestResults outcome={outcome}/>
  </div>
}

/** Recruiter fields for a coding question: languages, starter code, time limit and test cases. */
export function CodingQuestionFields({ value, onChange, codingAvailable }) {
  const coding = value.coding
  const tests = value.test_cases
  const setCoding = changes => onChange({ ...value, coding: { ...coding, ...changes } })
  const setTest = (index, changes) => onChange({ ...value, test_cases: tests.map((test, i) => i === index ? { ...test, ...changes } : test) })
  const toggleLanguage = (language, on) => {
    const languages = on ? [...new Set([...coding.languages, language])] : coding.languages.filter(item => item !== language)
    const starter = { ...coding.starter_code }
    if (!on) delete starter[language]
    setCoding({ languages, starter_code: starter })
  }
  return <div className="hx-coding-fields">
    {!codingAvailable && <p className="assessment-caveat">No code runner is configured on this server, so tests with coding questions can't be published yet. You can still write the question now. To enable publishing, set HIREX_JUDGE0_URL in the backend settings.</p>}
    <fieldset className="assessment-chip-field"><legend>Languages candidates can use</legend><div className="hx-language-picks">{Object.entries(LANGUAGE_LABELS).map(([id, label]) => <label key={id} className="assessment-inline-check"><input type="checkbox" checked={coding.languages.includes(id)} onChange={event => toggleLanguage(id, event.target.checked)}/>{label}</label>)}</div></fieldset>
    <label>Time limit per test (seconds)<input type="number" min="0.5" max="10" step="0.5" value={coding.time_limit_seconds} onChange={event => setCoding({ time_limit_seconds: event.target.value })}/></label>
    {coding.languages.map(language => <label key={language}>Starter code · {LANGUAGE_LABELS[language]} <small>optional</small>
      <CodeArea label={`Starter code for ${LANGUAGE_LABELS[language]}`} rows={5} value={coding.starter_code?.[language] || ''} onChange={next => setCoding({ starter_code: { ...coding.starter_code, [language]: next } })}/>
    </label>)}
    <div className="hx-test-editor">
      <b>Test cases</b>
      <small className="muted">The program reads the input from standard input; its printed output must match the expected output (trailing spaces and blank lines are ignored). Candidates see sample tests; hidden tests are used only for marking. Marks are shared equally across all tests.</small>
      {tests.map((test, index) => <div className="hx-test-case" key={index}>
        <div className="hx-test-case-head"><b>Test {index + 1}</b>
          <label className="assessment-inline-check"><input type="checkbox" checked={test.hidden} onChange={event => setTest(index, { hidden: event.target.checked })}/>Hidden from candidates</label>
          <button type="button" className="assessment-icon danger" aria-label={`Remove test ${index + 1}`} disabled={tests.length === 1} onClick={() => onChange({ ...value, test_cases: tests.filter((_, i) => i !== index) })}><Trash2 size={14}/></button>
        </div>
        <div className="hx-test-io">
          <label>Input<textarea rows="3" spellCheck={false} value={test.input} onChange={event => setTest(index, { input: event.target.value })}/></label>
          <label>Expected output<textarea required rows="3" spellCheck={false} value={test.expected_output} onChange={event => setTest(index, { expected_output: event.target.value })}/></label>
        </div>
      </div>)}
      <button type="button" className="assessment-button secondary" disabled={tests.length >= 20} onClick={() => onChange({ ...value, test_cases: [...tests, { ...blankTestCase(), hidden: true }] })}><Plus size={14}/>Add test case</button>
    </div>
  </div>
}

/** A submitted coding answer with its test results, for result pages and recruiter review. */
export function CodingReview({ question, onRecheck }) {
  const answer = question.answer && typeof question.answer === 'object' ? question.answer : null
  const evaluation = question.evaluation
  const [busy, setBusy] = useState(false)
  if (!answer?.source?.trim()) return <p><b>Your answer:</b> No code submitted</p>
  return <div className="hx-coding-review">
    <p><b>Language:</b> {LANGUAGE_LABELS[answer.language] || answer.language}</p>
    <pre className="hx-code-block">{answer.source}</pre>
    {evaluation?.error && <p className="hx-code-error">Not marked yet: {evaluation.error}</p>}
    {evaluation && !evaluation.error && evaluation.total != null && <TestResults outcome={evaluation}/>}
    {onRecheck && <button type="button" className="assessment-button secondary" disabled={busy} onClick={async () => { setBusy(true); try { await onRecheck(question) } finally { setBusy(false) } }}>
      <Play size={14}/>{busy ? 'Checking…' : 'Check code again'}
    </button>}
  </div>
}
