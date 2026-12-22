import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Bell, CalendarDays, CheckCheck, ExternalLink, Video, X } from 'lucide-react'
import { shownError } from './apiClient'

// Recruiter decisions, live HR interview invitations, application details and the notification inbox.

const DECISION_TONE = { shortlisted: 'blue', rejected: 'red', hired: 'green' }

const pad = value => String(value).padStart(2, '0')

/** ISO timestamp → value for a datetime-local input, in the browser's time zone. */
export function toLocalInput(iso) {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function formatRange(startIso, endIso) {
  const start = new Date(startIso)
  const end = new Date(endIso)
  const day = start.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })
  const time = date => date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
  const sameDay = start.toDateString() === end.toDateString()
  return sameDay ? `${day} · ${time(start)} – ${time(end)}` : `${day} ${time(start)} – ${end.toLocaleString()}`
}

function timeAgo(iso) {
  const seconds = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 60) return 'Just now'
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`
  return new Date(iso).toLocaleDateString()
}

export function DecisionBadge({ app, placeholder = false }) {
  if (!app?.decision) return placeholder ? <span className="muted">—</span> : null
  return <span className={`badge ${DECISION_TONE[app.decision] || 'amber'}`}>{app.decision_label || app.decision}</span>
}

/** Whether a live HR interview can still be joined: not cancelled, and its end time has not passed. */
export const canJoinInterview = invite => Boolean(invite) && !invite.cancelled && new Date(invite.ends_at).getTime() >= Date.now()

/** Opens the recruiter's Google Meet link in a new tab, for as long as the interview can be joined. */
export function JoinMeetLink({ invite, jobTitle, short = false }) {
  if (!canJoinInterview(invite)) return null
  return <a className="hx-meet-link" href={invite.meeting_url} target="_blank" rel="noopener noreferrer"
    aria-label={jobTitle ? `Join the HR interview for ${jobTitle} on Google Meet` : undefined}>
    {short ? 'Join Meet' : 'Join on Google Meet'} <ExternalLink size={14} aria-hidden="true" />
  </a>
}

/** The candidate's live HR interviews that can still be joined, soonest first. */
export function LiveInterviewList({ applications }) {
  const open = (applications || []).filter(app => canJoinInterview(app.hr_interview))
    .sort((a, b) => new Date(a.hr_interview.starts_at) - new Date(b.hr_interview.starts_at))
  if (!open.length) return null
  return <section className="panel hx-live-interviews" aria-label="Live HR interviews">
    <h2>Live HR interview{open.length === 1 ? '' : 's'}</h2>
    <p className="muted">You meet the recruiter in Google Meet. It opens in a new tab.</p>
    {open.map(app => <HrInterviewCard key={app.id} invite={app.hr_interview} title={app.job_title} />)}
  </section>
}

/** The live HR interview invitation as the candidate (or recruiter) sees it. */
export function HrInterviewCard({ invite, title = 'Live HR interview' }) {
  if (!invite) return null
  const ended = new Date(invite.ends_at).getTime() < Date.now()
  return <div className={`hx-hr-card${invite.cancelled ? ' is-cancelled' : ''}`}>
    <div className="hx-hr-card-head">
      <Video size={16} aria-hidden="true" />
      <b>{title}</b>
      {invite.cancelled ? <span className="badge red">Cancelled</span> : ended ? <span className="badge amber">Ended</span> : <span className="badge green">Scheduled</span>}
    </div>
    <p><CalendarDays size={14} aria-hidden="true" /> {formatRange(invite.starts_at, invite.ends_at)}</p>
    {invite.note && <p className="hx-hr-note">{invite.note}</p>}
    <JoinMeetLink invite={invite} />
  </div>
}

function DialogShell({ labelledBy, onClose, children, as = 'div', ...props }) {
  const Tag = as
  useEffect(() => {
    const onKey = event => { if (event.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])
  return <div className="modal-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) onClose() }}>
    <Tag className="modal modal-form" role="dialog" aria-modal="true" aria-labelledby={labelledBy} {...props}>{children}</Tag>
  </div>
}

/** Candidate's apply form: optional details shared with the recruiter. */
export function ApplyDialog({ job, user, busy, error, onCancel, onSubmit }) {
  const [form, setForm] = useState({ phone: user?.phone_number || '', availability: '', portfolio_url: '', experience_summary: '', cover_letter: '' })
  const field = key => ({ value: form[key], onChange: event => setForm({ ...form, [key]: event.target.value }) })
  return <DialogShell as="form" labelledBy="apply-title" onClose={onCancel} onSubmit={event => { event.preventDefault(); onSubmit(form) }}>
    <div className="modal-head"><div>
      <p className="eyebrow">APPLICATION</p>
      <h2 id="apply-title">Apply for {job?.title || 'this role'}</h2>
      <p className="muted modal-sub">The recruiter sees these details with your application. Every field is optional. You can upload your resume after you apply.</p>
    </div><button type="button" className="icon-button modal-close" aria-label="Close" onClick={onCancel}><X size={18} /></button></div>
    <div className="modal-body">
      <div className="hx-form-pair">
        <label>Phone number<input type="tel" maxLength="40" autoComplete="tel" placeholder="+91 98765 43210" {...field('phone')} /></label>
        <label>Availability<input maxLength="120" placeholder="e.g. Immediately, or after exams in May" {...field('availability')} /></label>
      </div>
      <label>Portfolio or GitHub link<input type="url" maxLength="500" pattern="https?://.+" title="Start the link with http:// or https://" placeholder="https://github.com/your-name" {...field('portfolio_url')} /></label>
      <label>Experience summary<textarea rows="4" maxLength="4000" placeholder="Projects, internships or work relevant to this role" {...field('experience_summary')} /></label>
      <label>Cover note<textarea rows="5" maxLength="5000" placeholder="Why you are interested in this role" {...field('cover_letter')} /></label>
      {shownError(error) && <p className="hx-inline-error" role="alert">{error}</p>}
    </div>
    <div className="modal-actions">
      <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      <button className="primary" type="submit" disabled={busy}>{busy ? 'Submitting…' : 'Submit application'}</button>
    </div>
  </DialogShell>
}

function Detail({ label, children }) {
  return <div className="hx-detail"><dt>{label}</dt><dd>{children || <span className="muted">Not provided</span>}</dd></div>
}

/** Recruiter view of one application: candidate details, decision and the live HR interview invitation. */
export function ApplicationReviewDialog({ app, api, onClose, onUpdated }) {
  const invite = app.hr_interview && !app.hr_interview.cancelled ? app.hr_interview : null
  const [form, setForm] = useState(() => ({ starts_at: toLocalInput(invite?.starts_at), ends_at: toLocalInput(invite?.ends_at), meeting_url: invite?.meeting_url || '', note: invite?.note || '' }))
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const details = app.details || {}
  const portfolio = /^https?:\/\//i.test(details.portfolio_url || '') ? details.portfolio_url : null

  async function run(key, path, options, message) {
    setBusy(key); setError(''); setNotice('')
    try { onUpdated(await api(path, options)); setNotice(message) } catch (e) { setError(e.message) } finally { setBusy('') }
  }
  function decide(decision) {
    const name = app.student_name || 'this candidate'
    if (decision === 'rejected' && !window.confirm(`Mark ${name} as not selected? This closes the application and cancels any interviews that have not started. It cannot be undone.`)) return
    if (decision === 'hired' && !window.confirm(`Mark ${name} as hired? This closes the application. It cannot be undone.`)) return
    run(decision, `/api/applications/${app.id}/decision`, { method: 'POST', body: JSON.stringify({ decision }) }, 'Decision saved. The candidate has been notified.')
  }
  function sendInvite(event) {
    event.preventDefault()
    const start = new Date(form.starts_at); const end = new Date(form.ends_at)
    if (!form.starts_at || !form.ends_at || Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) { setError('Choose a start and end time.'); return }
    if (end <= start) { setError('The end time must be after the start time.'); return }
    run('invite', `/api/applications/${app.id}/hr-interview`, { method: 'PUT', body: JSON.stringify({ starts_at: start.toISOString(), ends_at: end.toISOString(), meeting_url: form.meeting_url.trim(), note: form.note }) },
      invite ? 'Invitation updated. The candidate has been notified.' : 'Invitation sent. The candidate has been notified.')
  }
  function cancelInvite() {
    if (!window.confirm('Cancel this HR interview? The candidate will be notified.')) return
    run('cancel', `/api/applications/${app.id}/hr-interview`, { method: 'DELETE' }, 'Invitation cancelled. The candidate has been notified.')
  }
  function setStart(value) {
    const next = { ...form, starts_at: value }
    // Suggest a 30-minute slot when the end is empty or no longer after the start.
    if (value && (!form.ends_at || new Date(form.ends_at) <= new Date(value))) next.ends_at = toLocalInput(new Date(new Date(value).getTime() + 30 * 60000).toISOString())
    setForm(next)
  }

  return <DialogShell labelledBy="review-title" onClose={onClose}>
    <div className="modal-head"><div>
      <p className="eyebrow">APPLICATION REVIEW</p>
      <h2 id="review-title">{app.student_name}</h2>
      <p className="muted modal-sub">{app.job_title} · ATS {app.score == null ? 'pending' : `${app.score}/100`} · {app.current_stage}</p>
    </div><button type="button" className="icon-button modal-close" aria-label="Close" onClick={onClose}><X size={18} /></button></div>
    <div className="modal-body hx-review">
      {notice && <p className="hx-inline-notice" role="status">{notice}</p>}
      {shownError(error) && <p className="hx-inline-error" role="alert">{error}</p>}

      <section className="hx-review-section" aria-labelledby="review-details">
        <h3 id="review-details">Candidate details</h3>
        <dl className="hx-details">
          <Detail label="Email">{app.student_email}</Detail>
          <Detail label="Phone">{details.phone}</Detail>
          <Detail label="Availability">{details.availability}</Detail>
          <Detail label="Portfolio">{portfolio && <a href={portfolio} target="_blank" rel="noopener noreferrer">{portfolio} <ExternalLink size={12} aria-hidden="true" /></a>}</Detail>
          <Detail label="Experience summary">{details.experience_summary && <span className="hx-pre">{details.experience_summary}</span>}</Detail>
          <Detail label="Cover note">{details.cover_letter && <span className="hx-pre">{details.cover_letter}</span>}</Detail>
        </dl>
      </section>

      <section className="hx-review-section" aria-labelledby="review-decision">
        <h3 id="review-decision">Decision {app.decision && <DecisionBadge app={app} />}</h3>
        {app.closed
          ? <p className="muted">This application is closed. Its decision and interviews can no longer be changed.</p>
          : <>
            <p className="muted">The candidate is notified of each decision. Not selected and Hired close the application.</p>
            <div className="hx-decision-actions">
              <button type="button" className="secondary" disabled={!!busy || app.decision === 'shortlisted'} onClick={() => decide('shortlisted')}>{busy === 'shortlisted' ? 'Saving…' : app.decision === 'shortlisted' ? 'Shortlisted' : 'Shortlist'}</button>
              <button type="button" className="primary" disabled={!!busy} onClick={() => decide('hired')}>{busy === 'hired' ? 'Saving…' : 'Mark hired'}</button>
              <button type="button" className="danger-button" disabled={!!busy} onClick={() => decide('rejected')}>{busy === 'rejected' ? 'Saving…' : 'Not selected'}</button>
            </div>
          </>}
      </section>

      <section className="hx-review-section" aria-labelledby="review-hr">
        <h3 id="review-hr">Live HR interview</h3>
        {app.hr_interview && <HrInterviewCard invite={app.hr_interview} title="Current invitation" />}
        {!app.closed && <form className="hx-hr-form" onSubmit={sendInvite}>
          <p className="muted">Create the meeting in Google Meet first, then paste its link here. HireX sends the invitation and shows the link to the candidate; it does not create the meeting.</p>
          <div className="hx-form-pair">
            <label>Starts<input type="datetime-local" required min={toLocalInput(new Date().toISOString())} value={form.starts_at} onChange={event => setStart(event.target.value)} /></label>
            <label>Ends<input type="datetime-local" required min={form.starts_at || undefined} value={form.ends_at} onChange={event => setForm({ ...form, ends_at: event.target.value })} /></label>
          </div>
          <label>Google Meet link<input type="url" required maxLength="500" placeholder="https://meet.google.com/abc-defg-hij" value={form.meeting_url} onChange={event => setForm({ ...form, meeting_url: event.target.value })} /></label>
          <label>Message to the candidate <small>optional</small><textarea rows="3" maxLength="1000" value={form.note} onChange={event => setForm({ ...form, note: event.target.value })} /></label>
          <div className="hx-decision-actions">
            <button className="primary" type="submit" disabled={!!busy}>{busy === 'invite' ? 'Sending…' : invite ? 'Update invitation' : 'Send invitation'}</button>
            {invite && <button type="button" className="secondary" disabled={!!busy} onClick={cancelInvite}>{busy === 'cancel' ? 'Cancelling…' : 'Cancel invitation'}</button>}
          </div>
        </form>}
      </section>
    </div>
    <div className="modal-actions"><button type="button" className="secondary" onClick={onClose}>Close</button></div>
  </DialogShell>
}

/** Top-bar bell with the signed-in user's notifications. `onOpen(link)` opens the app area a notice points to. */
export function NotificationBell({ api, onOpen }) {
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState([])
  const [unread, setUnread] = useState(0)
  const [status, setStatus] = useState('idle')
  const apiRef = useRef(api)
  const wrapRef = useRef(null)
  const buttonRef = useRef(null)
  apiRef.current = api

  const refresh = useCallback(async () => {
    try {
      const data = await apiRef.current('/api/notifications?limit=30')
      setItems(data.items || []); setUnread(data.unread || 0); setStatus('ready')
    } catch { setStatus('error') }
  }, [])

  useEffect(() => {
    refresh()
    const timer = window.setInterval(() => { if (!document.hidden) refresh() }, 60000)
    return () => window.clearInterval(timer)
  }, [refresh])

  useEffect(() => {
    if (!open) return undefined
    const onDown = event => { if (wrapRef.current && !wrapRef.current.contains(event.target)) setOpen(false) }
    const onKey = event => { if (event.key === 'Escape') { setOpen(false); buttonRef.current?.focus() } }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [open])

  async function choose(item) {
    if (!item.read) {
      setItems(list => list.map(row => row.id === item.id ? { ...row, read: true } : row)); setUnread(count => Math.max(0, count - 1))
      apiRef.current(`/api/notifications/${item.id}/read`, { method: 'POST' }).catch(refresh)
    }
    setOpen(false)
    if (item.link) onOpen(item.link)
  }
  async function markAll() {
    try { await apiRef.current('/api/notifications/read-all', { method: 'POST' }); setItems(list => list.map(row => ({ ...row, read: true }))); setUnread(0) } catch { setStatus('error') }
  }

  const label = unread ? `Notifications, ${unread} unread` : 'Notifications'
  return <div className="hx-bell-wrap" ref={wrapRef}>
    <button ref={buttonRef} type="button" className="notification-control hx-bell" aria-haspopup="dialog" aria-expanded={open} aria-label={label} title={label}
      onClick={() => { setOpen(value => !value); if (!open) refresh() }}>
      <Bell size={17} />{unread > 0 && <span className="hx-bell-count" aria-hidden="true">{unread > 99 ? '99+' : unread}</span>}
    </button>
    {open && <div className="hx-bell-panel" role="dialog" aria-label="Notifications">
      <div className="hx-bell-head"><b>Notifications</b>{unread > 0 && <button type="button" className="hx-bell-mark" onClick={markAll}><CheckCheck size={14} /> Mark all read</button>}</div>
      {status === 'error' && <p className="hx-bell-empty">Notifications could not be loaded. <button type="button" className="hx-bell-mark" onClick={refresh}>Retry</button></p>}
      {status !== 'error' && !items.length && <p className="hx-bell-empty">{status === 'ready' ? 'You are all caught up.' : 'Loading…'}</p>}
      {items.length > 0 && <ul className="hx-bell-list">{items.map(item => <li key={item.id}>
        <button type="button" className={`hx-bell-item${item.read ? '' : ' is-unread'}`} onClick={() => choose(item)}>
          <span className="hx-bell-dot" aria-hidden="true" />
          <span className="hx-bell-text"><b>{item.title}</b><span>{item.body}</span><small>{timeAgo(item.created_at)}{item.read ? '' : ' · Unread'}</small></span>
        </button>
      </li>)}</ul>}
    </div>}
  </div>
}
