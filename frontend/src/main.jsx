import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './style.css'
import './design-system.css'
import './theme-nocturne.css'
import { installLiquidCards } from './liquidCards'

installLiquidCards()

class AppErrorBoundary extends React.Component {
  state = { error: null, componentStack: '' }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('HireX encountered a rendering error', error, info)
    this.setState({ componentStack: info.componentStack || '' })
  }

  render() {
    if (this.state.error) {
      return <main className="app-error" role="alert">
        <section>
          <p className="eyebrow">HIREX WORKSPACE</p>
          <h1>We couldn’t load this page</h1>
          <p>The page hit an unexpected error. Reload to try again. Your sign-in session is still saved.</p>
          {import.meta.env.DEV && <details className="app-error-details">
            <summary>Technical details</summary>
            <pre>{String(this.state.error?.message || this.state.error)}</pre>
            {this.state.componentStack && <pre>{this.state.componentStack}</pre>}
          </details>}
          <button type="button" className="primary" onClick={() => window.location.reload()}>Reload page</button>
        </section>
      </main>
    }
    return this.props.children
  }
}

createRoot(document.getElementById('root')).render(<AppErrorBoundary><App /></AppErrorBoundary>)
