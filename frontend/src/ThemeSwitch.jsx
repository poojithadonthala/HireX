import React, { useState } from 'react'
import { flushSync } from 'react-dom'
import { Moon, Sun } from 'lucide-react'
import { applyTheme, currentTheme } from './theme'

// Rocker switch: the top half (moon) is pressed in for the dark theme, the
// bottom half (sun) for the light theme. The new theme spreads out in a circle
// from the switch where the browser supports View Transitions.
export default function ThemeSwitch() {
  const [theme, setTheme] = useState(currentTheme)
  const light = theme === 'light'

  function toggle(event) {
    const next = light ? 'dark' : 'light'
    const change = () => flushSync(() => setTheme(applyTheme(next)))
    const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (!document.startViewTransition || reduceMotion) {
      change()
      return
    }
    const box = event.currentTarget.getBoundingClientRect()
    const root = document.documentElement.style
    root.setProperty('--nx-vt-x', `${box.left + box.width / 2}px`)
    root.setProperty('--nx-vt-y', `${box.top + box.height / 2}px`)
    document.startViewTransition(change)
  }

  return <button
    type="button"
    role="switch"
    aria-checked={light}
    aria-label="Light theme"
    title={light ? 'Switch to dark theme' : 'Switch to light theme'}
    className={`theme-rocker ${light ? 'is-light' : 'is-dark'}`}
    onClick={toggle}
  >
    <span className="theme-rocker-plate" aria-hidden="true">
      <span className="theme-rocker-half top"><Moon/></span>
      <span className="theme-rocker-half bottom"><Sun/></span>
    </span>
    <span className="theme-rocker-led" aria-hidden="true"/>
  </button>
}
