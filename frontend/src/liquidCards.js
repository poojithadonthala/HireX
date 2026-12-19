// Pointer light for stat cards, sidebar items and the starry primary buttons: the element under the pointer
// gets the pointer position as --mx / --my, and theme-nocturne.css paints a soft
// light there. The variables are cleared when the pointer leaves.
const CARD_SELECTOR = '.primary, .metric, .dashboard-summary-cards > div, .sidebar .nav-item, .panel, .job-card, .viz-card, .dashboard-chart-card, .assessment-card, .profile-card, .password-card, .admin-filter-panel, .interview-provider-note'

function onPointerMove(event) {
  const card = event.target instanceof Element ? event.target.closest(CARD_SELECTOR) : null
  if (!card) return
  const box = card.getBoundingClientRect()
  card.style.setProperty('--mx', `${event.clientX - box.left}px`)
  card.style.setProperty('--my', `${event.clientY - box.top}px`)
  // -1..1 across the card, used for the gentle 3D tilt on stat cards
  card.style.setProperty('--px', (((event.clientX - box.left) / box.width) * 2 - 1).toFixed(3))
  card.style.setProperty('--py', (((event.clientY - box.top) / box.height) * 2 - 1).toFixed(3))
}

function onPointerOut(event) {
  const card = event.target instanceof Element ? event.target.closest(CARD_SELECTOR) : null
  if (!card || card.contains(event.relatedTarget)) return
  card.style.removeProperty('--mx')
  card.style.removeProperty('--my')
  card.style.removeProperty('--px')
  card.style.removeProperty('--py')
}

export function installLiquidCards() {
  if (typeof window === 'undefined') return
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
  if (window.matchMedia?.('(hover: none)').matches) return
  document.addEventListener('pointermove', onPointerMove, { passive: true })
  document.addEventListener('pointerout', onPointerOut, { passive: true })
}
