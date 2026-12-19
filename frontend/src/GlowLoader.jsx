import React from 'react'

// HireX loading animation: a glowing glass shape that slowly changes shape, turns and shifts between the
// HireX blue and green. Styling and motion live in theme-nocturne.css (.nx-glow). Pass `label` when the
// loader stands alone so screen readers announce it; leave it out when nearby text already does.
export default function GlowLoader({ size, label }) {
  return <span
    className="nx-glow"
    role={label ? 'status' : undefined}
    aria-label={label}
    aria-hidden={label ? undefined : 'true'}
    style={size ? { '--nx-glow-size': `${size}px` } : undefined}
  >
    <span className="nx-glow-halo"/>
    <span className="nx-glow-shape"><span className="nx-glow-core"/></span>
  </span>
}
