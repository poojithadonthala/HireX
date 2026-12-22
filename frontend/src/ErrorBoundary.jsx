import React from 'react'
import ErrorPage from './ErrorPage'

// Catches errors thrown while React draws a page. Inside the app it keeps the sidebar and header usable, and a new
// `resetKey` (another page) clears the error. `standalone` is the last resort around the whole app.
export default class ErrorBoundary extends React.Component {
  state = { error: null, componentStack: '' }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('HireX encountered a rendering error', error, info)
    this.setState({ componentStack: info.componentStack || '' })
  }

  componentDidUpdate(previousProps, previousState) {
    if (previousState.error && this.state.error && previousProps.resetKey !== this.props.resetKey) this.reset()
  }

  reset = () => this.setState({ error: null, componentStack: '' })

  render() {
    const { error, componentStack } = this.state
    const { children, standalone, onHome } = this.props
    if (!error) return children
    return <ErrorPage
      kind="crash"
      standalone={standalone}
      onRetry={standalone ? () => window.location.reload() : this.reset}
      retryLabel={standalone ? 'Reload page' : undefined}
      onHome={onHome && (() => { this.reset(); onHome() })}
    >
      {import.meta.env.DEV && <details className="app-error-details">
        <summary>Technical details (development only)</summary>
        <pre>{String(error?.message || error)}</pre>
        {componentStack && <pre>{componentStack}</pre>}
      </details>}
    </ErrorPage>
  }
}
