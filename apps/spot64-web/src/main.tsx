import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { registerSW } from 'virtual:pwa-register'
import { initializeDesktop, isDesktop } from './platform'
import { DesktopHost } from './components/DesktopHost'
import { startupFailure, type StartupFailure } from './errorWords'
import { initializeBoardAppearance } from './boardAppearance'
import { applyNotationStyle, readNotationStyle } from './notationStyle'
import { initializeBoardSounds } from './boardSounds'

if (!isDesktop()) {
  const workers = navigator.serviceWorker
  if (import.meta.env.PROD && workers && !workers.controller && typeof PerformanceObserver !== 'undefined') {
    // Workbox can only intercept requests made after this document is claimed.
    const missed = new Set<string>()
    let controlledAt = Infinity
    const cacheMissed = () => {
      if (!workers.controller || !missed.size) return
      workers.controller.postMessage({ type: 'CACHE_URLS', payload: { urlsToCache: [...missed] } })
      missed.clear()
    }
    new PerformanceObserver(list => {
      for (const entry of list.getEntries()) {
        // A request started before control can finish after controllerchange.
        if (entry.startTime > controlledAt) continue
        const url = new URL(entry.name)
        if (url.origin === location.origin && url.href === url.origin + url.pathname && url.pathname.startsWith('/assets/') && url.pathname.endsWith('.js')) {
          missed.add(url.href)
        }
      }
      cacheMissed()
    }).observe({ type: 'resource', buffered: true })
    workers.addEventListener('controllerchange', () => {
      controlledAt = performance.now()
      cacheMissed()
    }, { once: true })
  }
  registerSW({ immediate: true })
}

initializeBoardAppearance()

// Reuse the parser's preloads. Leave space for the chessboard while the first images decode,
// so the surrounding screen can paint without showing an empty or flat-coloured board.
const boardTexture = document.querySelector<HTMLLinkElement>('link[data-board-texture]')!.href
const texture = CSS.supports('background-image', 'image-set(url("probe.avif") type("image/avif"))')
  ? boardTexture : boardTexture.replace(/\.avif$/, '.webp')
function decodeBoardArtwork(flag: 'pendingBoardTexture' | 'pendingBoardPieces', urls: string[]) {
  const { dataset } = document.documentElement
  dataset[flag] = ''
  // If a file is unavailable, reveal the board and let its normal image/colour fallback draw.
  void Promise.allSettled(urls.map(url => {
    const image = new Image()
    image.src = url
    return image.decode()
  })).then(() => { delete dataset[flag] })
}
decodeBoardArtwork('pendingBoardTexture', [texture])
decodeBoardArtwork('pendingBoardPieces', Array.from(document.querySelectorAll<HTMLLinkElement>('link[data-board-piece]'), link => link.href))

applyNotationStyle(readNotationStyle())
initializeBoardSounds()

const rootElement = document.getElementById('root')!
const root = createRoot(rootElement)

if (isDesktop()) {
  rootElement.textContent = 'Starting Spot64…'
  rootElement.setAttribute('role', 'status')
  const renderDesktop = (initialError: StartupFailure | null) => {
    rootElement.removeAttribute('role')
    root.render(<StrictMode><DesktopHost initialError={initialError} /></StrictMode>)
  }
  void initializeDesktop(() => renderDesktop(null)).catch(error => renderDesktop(startupFailure(error)))
} else {
  root.render(<StrictMode><App /></StrictMode>)
}
