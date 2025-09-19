import { contextBridge } from 'electron'
import { electronAPI } from '@electron-toolkit/preload'

// Custom APIs for renderer
type ToolEventFrame = { kind: 'tool_event'; tool?: string; args?: unknown; result?: unknown; error?: string }
type DeltaFrame = { kind: 'delta'; content: string }
type FinalFrame = { kind: 'final'; message: string; actions: unknown[]; tool_calls: number }
type PingFrame = { kind: 'ping' }
type SSEFrame = ToolEventFrame | DeltaFrame | FinalFrame | PingFrame

const api = {
  get: async function <T>(path: string): Promise<T> {
    const res = await fetch(`http://127.0.0.1:3100${path}`)
    if (!res.ok) throw new Error(await res.text())
    return res.json() as Promise<T>
  },
  post: async function <T>(path: string, body?: unknown): Promise<T> {
    const res = await fetch(`http://127.0.0.1:3100${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json() as Promise<T>
  },
  health: async function () {
    return api.get('/health')
  },
  // Chat endpoints
  chat: async function (sessionId: string, message: string) {
    return api.post('/agent/chat', { session_id: sessionId, message })
  },
  chatStream: function (
    sessionId: string,
    message: string,
    handlers: {
      onDelta?: (t: string) => void
      onToolEvent?: (e: ToolEventFrame) => void
      onFinal?: (f: FinalFrame) => void
      onError?: (err: unknown) => void
      onOpen?: () => void
    }
  ) {
    const url = `http://127.0.0.1:3100/agent/chat/stream?session_id=${encodeURIComponent(sessionId)}&message=${encodeURIComponent(message)}`
    const es = new EventSource(url)
    let gotFinal = false

    es.onopen = () => {
      try { handlers.onOpen?.() } catch (err) { console.error(err) }
    }

    es.onmessage = (ev) => {
      try {
        const frame = JSON.parse(ev.data) as SSEFrame
        if (frame.kind === 'delta') {
          handlers.onDelta?.(frame.content)
        } else if (frame.kind === 'tool_event') {
          handlers.onToolEvent?.(frame)
        } else if (frame.kind === 'final') {
          gotFinal = true
          handlers.onFinal?.(frame)
          // Close proactively after final to avoid spurious onerror
          try { es.close() } catch { /* normal close after final */ }
        }
      } catch (e) {
        handlers.onError?.(e)
      }
    }

    es.onerror = (e) => {
      // Many EventSource impls fire onerror when the server closes the stream normally.
      // If we already received "final", ignore this as a normal close.
      if (gotFinal) {
        try { es.close() } catch { /* normal close after final */ }
        return
      }
      handlers.onError?.(e)
      try { es.close() } catch { /* close on error */ }
    }

    return es
  }
}

// Use `contextBridge` APIs to expose Electron APIs to
// renderer only if context isolation is enabled, otherwise
// just add to the DOM global.
if (process.contextIsolated) {
  try {
    contextBridge.exposeInMainWorld('electron', electronAPI)
    contextBridge.exposeInMainWorld('api', api)
  } catch (error) {
    console.error(error)
  }
} else {
  // @ts-ignore (define in dts)
  window.electron = electronAPI
  // @ts-ignore (define in dts)
  window.api = api
}
