import React from 'react'

// HireX orb mark: three glowing orbs set in a triangle, each trailing a soft
// streak of light. `intro` spins them in from the centre before they settle
// into a slow orbit (styles in theme-nocturne.css, "Sign-in intro").
export default function OrbMark({ size = 40, intro = false, className = '' }) {
  return (
    <span
      className={`orb-mark${intro ? ' is-intro' : ''}${className ? ` ${className}` : ''}`}
      style={{ '--orb-size': `${size}px` }}
      aria-hidden="true"
    >
      <i style={{ '--k': 0 }}/>
      <i style={{ '--k': 1 }}/>
      <i style={{ '--k': 2 }}/>
    </span>
  )
}
