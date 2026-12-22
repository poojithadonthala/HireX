import React, { useCallback, useEffect, useState } from 'react'
import ErrorPage from './ErrorPage'
import { announceServerBack, apiFetch } from './apiClient'

const API = import.meta.env.VITE_API_URL || ''
const RECHECK_MS = 30_000

// Covers the app while the server says it is under maintenance. The app stays mounted underneath, so an answer someone
// is typing is still there when the server comes back. apiFetch raises 'hirex:maintenance' for any request that meets it.
export default function MaintenanceGate({ children }) {
  const [active, setActive] = useState(false)

  const check = useCallback(async () => {
    try {
      const response = await apiFetch({ base: API, path: '/api/health' })
      if (response.ok) setActive((await response.json()).status === 'maintenance')
    } catch { /* The server is not answering at all; the next check tries again. */ }
  }, [])

  useEffect(() => {
    const start = () => setActive(true)
    window.addEventListener('hirex:maintenance', start)
    // Someone signed in finds out from their first request; the sign-in page makes none, so ask once.
    if (!localStorage.getItem('token')) check()
    return () => window.removeEventListener('hirex:maintenance', start)
  }, [check])

  useEffect(() => {
    if (!active) return undefined
    const timer = window.setInterval(check, RECHECK_MS)
    return () => { window.clearInterval(timer); announceServerBack() }
  }, [active, check])

  return <>
    <div style={{ display: 'contents' }} inert={active}>{children}</div>
    {active && <div className="hx-maintenance"><ErrorPage kind="maintenance" standalone onRetry={check} retryLabel="Check again"/></div>}
  </>
}
