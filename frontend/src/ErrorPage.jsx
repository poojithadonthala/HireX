import React, { useEffect, useId, useRef } from 'react'
import { ArrowLeft, CloudOff, Home, LogOut, RefreshCw } from 'lucide-react'
import OrbMark from './OrbMark'
import { ERROR_PAGES } from './errors'

// Names the browser tab after the error page on top. Two can be open at once (maintenance covers the page underneath),
// so closing one goes back to the other, or to the app's own title.
const appTitle = document.title
const openPages = []
function nameTab() {
  document.title = openPages.length ? `${openPages.at(-1).tab} | HireX` : appTitle
}

// The big number, with the HireX orbs circling inside its first zero. Without a number the orbs stand alone.
function ErrorMark({ code, still }) {
  const zero = code ? code.indexOf('0') : -1
  return <div className={`hx-error-mark${code ? '' : ' is-orbs'}${still ? ' is-still' : ''}`} aria-hidden="true">
    {code
      ? [...code].map((digit, index) => index === zero
        ? <span className="hx-error-zero" key={index}><OrbMark/></span>
        : <span key={index}>{digit}</span>)
      : <span className="hx-error-zero"><OrbMark/></span>}
  </div>
}

/**
 * One page for every problem that stops a whole page from showing. `kind` picks the words from errors.js; `title` and
 * `text` replace them when the caller knows more. A button appears only when its handler is given, so none is a dead end.
 * `standalone` is for use without the app's own sidebar and header.
 */
export default function ErrorPage({ kind = 'server', title, text, onRetry, retryLabel = 'Try again', onHome, onBack, onSignOut, standalone = false, children }) {
  const page = ERROR_PAGES[kind] || ERROR_PAGES.server
  const heading = useRef(null)
  const headingId = useId()

  // Move keyboard and screen-reader users to the message, and name the browser tab after it while it is shown.
  useEffect(() => {
    heading.current?.focus({ preventScroll: true })
    const entry = { tab: page.tab }
    openPages.push(entry)
    nameTab()
    return () => { openPages.splice(openPages.indexOf(entry), 1); nameTab() }
  }, [page.tab])

  const actions = [
    onRetry && { label: retryLabel, icon: RefreshCw, onClick: onRetry },
    onHome && { label: 'Back to Home', icon: Home, onClick: onHome },
    onBack && { label: 'Go Back', icon: ArrowLeft, onClick: onBack },
    onSignOut && { label: 'Sign out', icon: LogOut, onClick: onSignOut },
  ].filter(Boolean)

  const body = <div className="hx-error" role="group" aria-labelledby={headingId}>
    <ErrorMark code={page.code} still={kind === 'offline'}/>
    <div className="hx-error-body">
      {page.code && <p className="sr-only">Error {page.code}</p>}
      <h1 id={headingId} ref={heading} tabIndex={-1}>{title || page.title}</h1>
      <p className="hx-error-text">{text || page.text}</p>
      {actions.length > 0 && <div className="hx-error-actions">
        {actions.map(({ label, icon: Icon, onClick }, index) => <button key={label} type="button" className={index ? 'secondary' : 'primary'} onClick={() => onClick()}>
          <Icon size={16} aria-hidden="true"/> {label}
        </button>)}
      </div>}
      {children}
    </div>
  </div>

  if (!standalone) return body
  return <main className="app-error">
    <div className="hx-error-brand"><div className="brand-mark">H</div><span>Hire<span>X</span></span></div>
    {body}
    <p className="hx-error-foot">© {new Date().getFullYear()} HireX · Hiring with clarity</p>
  </main>
}

/** A list or panel whose data did not load, with a way to ask for it again. */
export function LoadProblem({ title = "This couldn't be loaded", text = 'Nothing is lost. Try again in a moment.', onRetry }) {
  return <div className="empty-inline hx-load-problem" role="alert">
    <CloudOff size={24} aria-hidden="true"/>
    <b>{title}</b>
    <p>{text}</p>
    {onRetry && <button type="button" className="secondary" onClick={() => onRetry()}><RefreshCw size={16} aria-hidden="true"/> Try again</button>}
  </div>
}

/** Browsers keep the page you came from in the history; a link opened in a new tab has nothing to go back to. */
export const canGoBack = () => window.history.length > 1
