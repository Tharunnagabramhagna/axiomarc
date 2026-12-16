import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/globals.css'
import './styles/system.css'
import { App } from './app/App'

const container = document.getElementById('root')
if (!container) throw new Error('Missing application root')

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
