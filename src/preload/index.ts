import { contextBridge } from 'electron'
import { electronAPI } from '@electron-toolkit/preload'

// Custom APIs for renderer
const api = {
  get: async function<T>(path: string): Promise<T> {
    const res = await fetch(`http://127.0.0.1:3100${path}`)
    if (!res.ok) throw new Error(await res.text())
    return res.json() as Promise<T>
  },
  post: async function<T>(path: string, body?:any): Promise<T> {
    const res = await fetch(`http://127.0.0.1:3100${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined,
    })
    if (!res.ok) throw new Error(await res.text())
    return res.json() as Promise<T>
  },
  health: async function() {
    return api.get('/health')
  },
  clickAt: async function(x: number, y: number) {
    return api.post('/ui/click', { x, y })
  },
  typeText: async function(text: string) {
    return api.post('/ui/type', { text })
  },
  runAgent: async function(message: string) {
    return api.post('/agent/run', { message })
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
