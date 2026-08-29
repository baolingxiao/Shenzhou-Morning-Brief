import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './index.css'

async function clearStaleAppShell() {
  if ('serviceWorker' in navigator) {
    const registrations = await navigator.serviceWorker.getRegistrations()
    const unregistered = await Promise.all(registrations.map((registration) => registration.unregister()))
    if (unregistered.some(Boolean)) {
      window.location.reload()
      return false
    }
  }
  return true
}

void clearStaleAppShell().then((ready) => {
  if (!ready) return
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
})
