import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import ErrorBoundary from './ErrorBoundary'
import MaintenanceGate from './MaintenanceGate'
import './style.css'
import './design-system.css'
import './theme-nocturne.css'
import { installLiquidCards } from './liquidCards'

installLiquidCards()

function reloadHome() {
  window.history.replaceState(null, '', import.meta.env.BASE_URL)
  window.location.reload()
}

createRoot(document.getElementById('root')).render(
  <ErrorBoundary standalone onHome={reloadHome}><MaintenanceGate><App /></MaintenanceGate></ErrorBoundary>,
)
