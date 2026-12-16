import React, { useEffect, useLayoutEffect, useRef, useState } from 'react'
import OrbMark from './OrbMark'

const SEEN_KEY = 'hirex-intro-seen'
const INTRO_MS = 2100

function shouldPlay() {
  if (typeof window === 'undefined') return false
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return false
  try { return sessionStorage.getItem(SEEN_KEY) !== '1' } catch { return true }
}

// Opening sequence for the sign-in page: the orbs spin in on a dark screen,
// "HireX" appears, then the screen lifts and the page content rises in.
// Plays once per browser tab; a click or any key skips it.
export default function AuthIntro() {
  const ref = useRef(null)
  const shellRef = useRef(null)
  const [play, setPlay] = useState(shouldPlay)

  // On mount: remember it was shown, and hold the page's rise-in
  // (.with-intro adds a delay in CSS) until the intro has lifted.
  useLayoutEffect(() => {
    const shell = ref.current?.parentElement
    shellRef.current = shell
    try { sessionStorage.setItem(SEEN_KEY, '1') } catch { /* private mode */ }
    if (!play || !shell) return undefined
    shell.classList.add('with-intro')
    const release = setTimeout(() => shell.classList.remove('with-intro'), INTRO_MS + 2600)
    return () => {
      clearTimeout(release)
      shell.classList.remove('with-intro')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (!play) return undefined
    const skip = () => {
      shellRef.current?.classList.remove('with-intro')
      setPlay(false)
    }
    const timer = setTimeout(() => setPlay(false), INTRO_MS + 700)
    window.addEventListener('keydown', skip, { once: true })
    return () => {
      clearTimeout(timer)
      window.removeEventListener('keydown', skip)
    }
  }, [play])

  if (!play) return <span ref={ref} hidden/>
  return (
    <div
      ref={ref}
      className="auth-intro"
      aria-hidden="true"
      onClick={() => {
        shellRef.current?.classList.remove('with-intro')
        setPlay(false)
      }}
    >
      <OrbMark size={150} intro/>
      <p className="auth-intro-word">Hire<span>X</span></p>
    </div>
  )
}
