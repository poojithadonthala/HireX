import React from 'react'

// Figure-eight path; pathLength="100" lets the CSS dashes run in percent of the loop.
const LOOP = 'M36 24 C44 13 61 13 61 24 C61 35 44 35 36 24 C28 13 11 13 11 24 C11 35 28 35 36 24 Z'

// A neon comet tracing an infinity loop. Styling and motion live in
// theme-nocturne.css (.nx-infinity). Pass `label` when the loader stands alone
// so screen readers announce it; leave it out when nearby text already does.
export default function InfinityLoader({ size, label }) {
  return <span
    className="nx-infinity"
    role={label ? 'status' : undefined}
    aria-label={label}
    aria-hidden={label ? undefined : 'true'}
    style={size ? { '--nx-loader-w': `${size}px` } : undefined}
  >
    <svg viewBox="0 0 72 48" focusable="false">
      <path className="nx-inf-track" d={LOOP} pathLength="100"/>
      <path className="nx-inf-tail nx-inf-tail-1" d={LOOP} pathLength="100"/>
      <path className="nx-inf-tail nx-inf-tail-2" d={LOOP} pathLength="100"/>
      <path className="nx-inf-tail nx-inf-tail-3" d={LOOP} pathLength="100"/>
      <path className="nx-inf-head" d={LOOP} pathLength="100"/>
    </svg>
  </span>
}
