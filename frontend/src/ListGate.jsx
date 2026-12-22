import React from 'react'
import GlowLoader from './GlowLoader'
import { LoadProblem } from './ErrorPage'

// Stands in for a list until its data has arrived, so a page never says "nothing here" while loading or after a
// failure. `state` is 'loading', 'failed' or 'ready'; `label` names the list, for example "job roles".
export default function ListGate({ state, onRetry, label, children }) {
  if (state === 'loading') return <p className="muted final-loading" role="status"><GlowLoader/>Loading {label}…</p>
  if (state === 'failed') return <LoadProblem title={`We couldn't load the ${label}`} onRetry={onRetry}/>
  return children
}
