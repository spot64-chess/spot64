import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.tsx'
import { registerSW } from 'virtual:pwa-register'
import { isDesktop } from './platform'
import { DesktopHost } from './components/DesktopHost'
import { DEFAULT_BOARD_APPEARANCE, initializeBoardAppearance, pieceImage } from './boardAppearance'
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

const board = initializeBoardAppearance()

// Leave space for the default chessboard while its images decode (first-paint.js already fetches them),
// so the surrounding screen can paint without showing an empty or flat-coloured board.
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
if (board.boardTheme === DEFAULT_BOARD_APPEARANCE.boardTheme) {
  const avif = CSS.supports('background-image', 'image-set(url("probe.avif") type("image/avif"))')
  decodeBoardArtwork('pendingBoardTexture', [`/boards/${board.boardTheme}.${avif ? 'avif' : 'webp'}`])
}
if (board.pieceSet === DEFAULT_BOARD_APPEARANCE.pieceSet) {
  decodeBoardArtwork('pendingBoardPieces', [...'KQRBNPkqrbnp'].map(code => pieceImage(board.pieceSet, code)))
}

applyNotationStyle(readNotationStyle())
initializeBoardSounds()

const rootElement = document.getElementById('root')!
const root = createRoot(rootElement)

root.render(<StrictMode>{isDesktop() ? <DesktopHost /> : <App />}</StrictMode>)
