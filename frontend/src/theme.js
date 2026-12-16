// Light/dark theme state for HireX. The theme lives on <html data-theme> so the
// whole stylesheet (theme-nocturne.css) can react to it, and is remembered in
// localStorage. index.html applies the saved value before first paint.
const STORAGE_KEY = 'hirex-theme'
const THEME_COLORS = { dark: '#08151f', light: '#eceef1' }

export function readSavedTheme() {
  try {
    return localStorage.getItem(STORAGE_KEY) === 'light' ? 'light' : 'dark'
  } catch {
    return 'dark'
  }
}

export function currentTheme() {
  return document.documentElement.dataset.theme === 'light' ? 'light' : 'dark'
}

export function applyTheme(theme) {
  const next = theme === 'light' ? 'light' : 'dark'
  document.documentElement.dataset.theme = next
  const meta = document.querySelector('meta[name="theme-color"]')
  if (meta) meta.setAttribute('content', THEME_COLORS[next])
  try {
    localStorage.setItem(STORAGE_KEY, next)
  } catch {
    // Storage can be unavailable (private mode); the theme still applies for this visit.
  }
  return next
}
