import React, { useEffect, useRef } from 'react'

// Living backdrop for the sign-in page: three orbs circle the HireX wordmark on
// a tilted orbit with light trailing behind them, a soft light follows the
// cursor, and the wordmark and orbit drift slightly against the pointer.
// The shell gets --sx / --sy (px) and --px / --py (-1..1); CSS does the rest.
export default function AuthScene() {
  const ref = useRef(null)

  useEffect(() => {
    const shell = ref.current?.parentElement
    if (!shell) return undefined
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return undefined
    if (window.matchMedia?.('(hover: none)').matches) return undefined

    let frame = 0
    let last = null
    const apply = () => {
      frame = 0
      if (!last) return
      const box = shell.getBoundingClientRect()
      const x = last.clientX - box.left
      const y = last.clientY - box.top
      shell.style.setProperty('--sx', `${x}px`)
      shell.style.setProperty('--sy', `${y}px`)
      shell.style.setProperty('--px', ((x / box.width) * 2 - 1).toFixed(3))
      shell.style.setProperty('--py', ((y / box.height) * 2 - 1).toFixed(3))
    }
    const onMove = (event) => {
      last = event
      if (!frame) frame = requestAnimationFrame(apply)
    }
    window.addEventListener('pointermove', onMove, { passive: true })
    return () => {
      window.removeEventListener('pointermove', onMove)
      if (frame) cancelAnimationFrame(frame)
    }
  }, [])

  return (
    <div ref={ref} className="auth-scene" aria-hidden="true">
      <div className="auth-spot"/>
      <div className="auth-orbit">
        <div className="auth-orbit-spin">
          <i style={{ '--k': 0 }}/>
          <i style={{ '--k': 1 }}/>
          <i style={{ '--k': 2 }}/>
        </div>
      </div>
    </div>
  )
}
