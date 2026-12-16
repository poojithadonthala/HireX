import React, { useLayoutEffect, useRef } from 'react'

// One highlight that slides (on a spring, see .nav-halo in theme-nocturne.css)
// to whichever sidebar item is active, instead of each item painting its own.
// It re-measures after every render of the sidebar and when the nav resizes.
export default function NavHalo() {
  const ref = useRef(null)

  useLayoutEffect(() => {
    const halo = ref.current
    const nav = halo?.parentElement
    if (!nav) return undefined

    const place = () => {
      const active = nav.querySelector('.nav-item.active')
      if (!active) {
        halo.style.opacity = '0'
        return
      }
      const navBox = nav.getBoundingClientRect()
      const itemBox = active.getBoundingClientRect()
      halo.style.opacity = '1'
      halo.style.width = `${itemBox.width}px`
      halo.style.height = `${itemBox.height}px`
      halo.style.transform = `translate(${itemBox.left - navBox.left + nav.scrollLeft}px, ${itemBox.top - navBox.top + nav.scrollTop}px)`
      // Jump into place on first paint, then glide on later changes.
      if (!halo.classList.contains('ready')) requestAnimationFrame(() => halo.classList.add('ready'))
    }

    place()
    const observer = new ResizeObserver(place)
    observer.observe(nav)
    return () => observer.disconnect()
  })

  return <span ref={ref} className="nav-halo" aria-hidden="true"/>
}
