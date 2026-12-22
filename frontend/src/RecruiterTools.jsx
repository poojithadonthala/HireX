import React, { useCallback, useEffect, useState } from 'react'
import { Ban, Filter, RotateCcw, ShieldCheck, Trophy } from 'lucide-react'
import { apiFetch, readJson, shownError } from './apiClient'
import ListGate from './ListGate'
import useRetryWhenBack from './useRetryWhenBack'

const RANK_DECISIONS = { hired: ['Hired', 'green'], rejected: ['Not selected', 'gray'], shortlisted: ['Shortlisted', 'blue'] }

// Recruiter tools: candidate ranking with adjustable weights, and suspending or reactivating student accounts.

function useAdminApi({ apiBase, token, onUnauthorized }) {
  return useCallback(async (path, options = {}) => {
    const response = await apiFetch({ base: apiBase, path, token, options, onUnauthorized })
    return readJson(response, { signedIn: true })
  }, [apiBase, token, onUnauthorized])
}

const COMPONENTS = ['ats', 'aptitude', 'coding', 'interview']
const SHORT_LABELS = { ats: 'ATS', aptitude: 'Aptitude', coding: 'Coding', interview: 'Interview' }
const EQUAL = { ats: 25, aptitude: 25, coding: 25, interview: 25 }
const value = number => (number === null || number === undefined ? '—' : Math.round(number))
const NO_FILTERS = { job_id: '', department: '', batch: '', complete_only: false }
const VIEW_KEY = 'hirex.ranking.view'

// The last ranking view, kept for this browser tab so returning from a candidate shows the same list.
function savedView() {
  try {
    const stored = JSON.parse(sessionStorage.getItem(VIEW_KEY) || 'null')
    if (!stored) return { filters: NO_FILTERS, weights: EQUAL }
    const weights = Object.fromEntries(COMPONENTS.map(key => [key, Math.max(0, Math.min(100, Number(stored.weights?.[key]) || 0))]))
    return { filters: { ...NO_FILTERS, ...stored.filters }, weights: COMPONENTS.some(key => weights[key] > 0) ? weights : EQUAL }
  } catch { return { filters: NO_FILTERS, weights: EQUAL } }
}

function evidenceText(key, evidence) {
  if (key === 'ats') return evidence.ats_job ? `Latest up-to-date analysis: ${evidence.ats_job}` : 'No up-to-date ATS analysis'
  if (key === 'aptitude') return `${evidence.aptitude_tests} submitted test${evidence.aptitude_tests === 1 ? '' : 's'} with aptitude questions`
  if (key === 'coding') return `${evidence.coding_tests} submitted test${evidence.coding_tests === 1 ? '' : 's'} with coding questions`
  return `${evidence.interviews} completed AI interview${evidence.interviews === 1 ? '' : 's'}`
}

// ------------------------------------------------------------------ candidate ranking

export function CandidateRanking({ token, apiBase, onUnauthorized, jobs, onOpenCandidate }) {
  const request = useAdminApi({ apiBase, token, onUnauthorized })
  const [initial] = useState(savedView)
  const [filters, setFilters] = useState(initial.filters)
  const [weights, setWeights] = useState(initial.weights)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const totalWeight = COMPONENTS.reduce((sum, key) => sum + Number(weights[key] || 0), 0)

  const load = useCallback(async (nextFilters, nextWeights) => {
    const params = new URLSearchParams()
    if (nextFilters.job_id) params.set('job_id', nextFilters.job_id)
    if (nextFilters.department) params.set('department', nextFilters.department)
    if (nextFilters.batch) params.set('batch', nextFilters.batch)
    if (nextFilters.complete_only) params.set('complete_only', 'true')
    COMPONENTS.forEach(key => params.set(`${key}_weight`, String(nextWeights[key])))
    setLoading(true); setError('')
    try { sessionStorage.setItem(VIEW_KEY, JSON.stringify({ filters: nextFilters, weights: nextWeights })) } catch { /* storage unavailable */ }
    try { setData(await request(`/api/admin/ranking?${params}`)) } catch (err) { setError(err.message) } finally { setLoading(false) }
  }, [request])

  useEffect(() => { load(initial.filters, initial.weights) }, [load, initial])
  useRetryWhenBack(!data && Boolean(error), () => load(filters, weights))

  const setFilter = (key, next) => setFilters(current => ({ ...current, [key]: next }))
  const setWeight = (key, next) => setWeights(current => ({ ...current, [key]: Math.max(0, Math.min(100, Number(next) || 0)) }))
  function submit(event) { event.preventDefault(); if (totalWeight > 0) load(filters, weights) }
  function reset() { setFilters(NO_FILTERS); setWeights(EQUAL); load(NO_FILTERS, EQUAL) }

  const rows = data?.rows || []
  return <div className="hx-ranking">
    <div className="page-title"><div>
      <p className="eyebrow">CANDIDATE RANKING</p>
      <h1>Candidate ranking</h1>
      <p className="muted">Combine stored ATS, test and AI interview results with weights you choose, then open a candidate to review the evidence.</p>
    </div></div>

    <form className="panel hx-ranking-controls" onSubmit={submit}>
      <div className="hx-ranking-section">
        <div className="filter-title"><Filter size={16} aria-hidden="true" /><b>Who to rank</b></div>
        <div className="hx-ranking-filters">
          <label>Job role
            <select value={filters.job_id} onChange={event => setFilter('job_id', event.target.value)}>
              <option value="">All students</option>
              {(jobs || []).map(job => <option key={job.id} value={job.id}>{job.title}</option>)}
            </select>
          </label>
          <label>Department
            <select value={filters.department} onChange={event => setFilter('department', event.target.value)}>
              <option value="">All departments</option>
              {(data?.options?.departments || []).map(item => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
          <label>Batch (academic years)
            <select value={filters.batch} onChange={event => setFilter('batch', event.target.value)}>
              <option value="">All batches</option>
              {(data?.options?.batches || []).map(item => <option key={item} value={item}>{item}</option>)}
            </select>
          </label>
        </div>
        <label className="hx-check">
          <input type="checkbox" checked={filters.complete_only} onChange={event => setFilter('complete_only', event.target.checked)} />
          <span>Only candidates who have every weighted score</span>
        </label>
      </div>
      <div className="hx-ranking-section">
        <div className="filter-title"><Trophy size={16} aria-hidden="true" /><b>Weights</b></div>
        <div className="hx-weights">
          {COMPONENTS.map(key => <label key={key} className="hx-weight">
            <span>{data?.labels?.[key] || SHORT_LABELS[key]}</span>
            <input type="range" min="0" max="100" step="5" value={weights[key]} onChange={event => setWeight(key, event.target.value)}
              aria-valuetext={`${weights[key]}, ${totalWeight ? Math.round(weights[key] / totalWeight * 100) : 0} percent of the score`} />
            <b>{totalWeight ? Math.round(weights[key] / totalWeight * 100) : 0}%</b>
          </label>)}
        </div>
        {totalWeight === 0 && <p className="hx-alert is-error" role="alert">Give at least one score a weight above zero.</p>}
      </div>
      <div className="hx-tool-actions">
        <button type="submit" className="primary" disabled={loading || totalWeight === 0}>{loading ? 'Ranking…' : 'Update ranking'}</button>
        <button type="button" className="secondary" disabled={loading} onClick={reset}><RotateCcw size={15} aria-hidden="true" /> Reset</button>
      </div>
    </form>

    {shownError(error) && <p className="hx-alert is-error" role="alert">{error}</p>}

    {!data && <ListGate state={error ? 'failed' : 'loading'} onRetry={() => load(filters, weights)} label="ranking"/>}
    {data && <section className="panel table-panel hx-ranking-results" aria-labelledby="hx-ranking-title">
      <div className="panel-head"><div>
        <h2 id="hx-ranking-title">{data.job ? `Ranking for ${data.job.title}` : 'Ranking of all students'}</h2>
        <p className="muted">{data.total} candidate{data.total === 1 ? '' : 's'}{data.total > rows.length ? `, showing the top ${rows.length}` : ''}. {data.note}</p>
      </div></div>
      {rows.length ? <div className="table-overflow"><table className="hx-ranking-table">
        <thead><tr>
          <th scope="col">Rank</th><th scope="col">Candidate</th><th scope="col">Score</th>
          {COMPONENTS.map(key => <th scope="col" key={key}>{SHORT_LABELS[key]} <small>{Math.round(data.weight_shares[key])}%</small></th>)}
        </tr></thead>
        <tbody>{rows.map(row => <tr key={row.student_id} className="clickable-row" tabIndex={0} onClick={() => onOpenCandidate?.(row.student_id)}
          onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onOpenCandidate?.(row.student_id) } }}
          aria-label={`Open candidate details for ${row.name}`}>
          <td><b className="hx-rank">{row.rank ?? '—'}</b></td>
          <td><div className="hx-ranking-person"><b>{row.name}</b><small>{[row.register_number, row.department, row.batch].filter(Boolean).join(' · ') || 'No profile details'}</small>{row.account_status === 'suspended' && <span className="badge red">Suspended</span>}{row.decision && <span className={`badge ${RANK_DECISIONS[row.decision]?.[1] || 'amber'}`}>{RANK_DECISIONS[row.decision]?.[0] || row.decision}</span>}</div></td>
          <td><div className="hx-ranking-score">{row.score === null ? <span className="muted">No scores</span> : <b>{value(row.score)}<small>/100</small></b>}
            <small className={row.coverage === row.weighted ? '' : 'is-partial'}>from {row.coverage} of {row.weighted} score{row.weighted === 1 ? '' : 's'}</small></div></td>
          {COMPONENTS.map(key => <td key={key} title={evidenceText(key, row.evidence)} className={row.components[key] === null ? 'hx-missing' : ''}>
            {value(row.components[key])}
          </td>)}
        </tr>)}</tbody>
      </table></div> : <div className="empty-inline"><Trophy size={22} aria-hidden="true" /><b>No candidates match</b><p>Try another job, department or batch, or turn off "Only candidates who have every weighted score".</p></div>}
    </section>}

    {data?.groups?.length > 0 && <section className="panel table-panel" aria-labelledby="hx-group-title">
      <div className="panel-head"><div>
        <h2 id="hx-group-title">Department and batch averages</h2>
        <p className="muted">Averages over the candidates in this ranking. A dash means nobody in the group has that score yet.</p>
      </div></div>
      <div className="table-overflow"><table className="hx-ranking-table">
        <thead><tr><th scope="col">Department</th><th scope="col">Batch</th><th scope="col">Candidates</th><th scope="col">Average score</th>{COMPONENTS.map(key => <th scope="col" key={key}>{SHORT_LABELS[key]}</th>)}</tr></thead>
        <tbody>{data.groups.map(group => <tr key={`${group.department}|${group.batch}`}>
          <td>{group.department}</td><td>{group.batch}</td><td>{group.candidates}{group.scored < group.candidates ? <small className="muted"> ({group.scored} scored)</small> : null}</td>
          <td><b>{value(group.average_score)}</b></td>
          {COMPONENTS.map(key => <td key={key} className={group.averages[key] === null ? 'hx-missing' : ''}>{value(group.averages[key])}</td>)}
        </tr>)}</tbody>
      </table></div>
    </section>}
  </div>
}

// ------------------------------------------------------------------ suspend / reactivate a student account

export function AccountStatusCard({ token, apiBase, onUnauthorized, profile, onChange }) {
  const request = useAdminApi({ apiBase, token, onUnauthorized })
  const [confirming, setConfirming] = useState(false)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  if (!profile || profile.role !== 'student') return null
  const suspended = profile.account_status === 'suspended'

  async function act(action) {
    setBusy(true); setError(''); setNotice('')
    try {
      const result = await request(`/api/admin/students/${profile.id}/${action}`, action === 'suspend'
        ? { method: 'POST', body: JSON.stringify({ reason }) } : { method: 'POST' })
      onChange?.(result)
      setConfirming(false); setReason('')
      setNotice(action === 'suspend' ? 'Account suspended. The student has been signed out.' : 'Account reactivated. The student can sign in again.')
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  return <section className={`panel hx-account ${suspended ? 'is-suspended' : ''}`} aria-labelledby="hx-account-title">
    <div className="hx-account-head">
      <span className="hx-tool-icon">{suspended ? <Ban size={20} aria-hidden="true" /> : <ShieldCheck size={20} aria-hidden="true" />}</span>
      <div>
        <p className="eyebrow">ACCOUNT ACCESS</p>
        <h2 id="hx-account-title">{suspended ? 'Account suspended' : 'Account active'}</h2>
        {suspended
          ? <p className="muted">Suspended {profile.suspended_at ? new Date(profile.suspended_at).toLocaleString() : ''}. {profile.suspended_reason ? <>Reason: {profile.suspended_reason}</> : 'No reason was recorded.'} The student cannot sign in. Their applications and results are kept.</p>
          : <p className="muted">The student can sign in and use HireX.</p>}
      </div>
      {!confirming && <button type="button" className={suspended ? 'primary' : 'secondary'} disabled={busy}
        onClick={() => (suspended ? act('reactivate') : setConfirming(true))}>{suspended ? (busy ? 'Reactivating…' : 'Reactivate account') : 'Suspend account'}</button>}
    </div>
    {confirming && <form className="hx-tool-form hx-suspend-form" onSubmit={event => { event.preventDefault(); act('suspend') }}>
      <p>Suspending signs {profile.name} out straight away and blocks sign-in until a recruiter reactivates the account. Nothing is deleted.</p>
      <label>Reason (optional, shown to recruiters only)
        <textarea autoFocus rows={2} maxLength={500} value={reason} onChange={event => setReason(event.target.value)} placeholder="For example, duplicate account" />
      </label>
      <div className="hx-tool-actions">
        <button type="submit" className="danger-button" disabled={busy}>{busy ? 'Suspending…' : 'Suspend account'}</button>
        <button type="button" className="secondary" disabled={busy} onClick={() => { setConfirming(false); setReason('') }}>Cancel</button>
      </div>
    </form>}
    {shownError(error) && <p className="hx-alert is-error" role="alert">{error}</p>}
    {notice && <p className="hx-alert" role="status">{notice}</p>}
  </section>
}
