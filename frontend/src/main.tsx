import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'

// Visitors to the chat never download the dashboard, and the other way round.
const Page = lazy(() => (location.pathname.startsWith('/dashboard') ? import('./dashboard/Dashboard') : import('./App')))

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={null}><Page /></Suspense>
  </StrictMode>,
)
