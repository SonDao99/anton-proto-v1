import { ElectronAPI } from '@electron-toolkit/preload'

declare global {
  interface Window {
    electron: ElectronAPI
    api: {
      get: <T>(path: string) => Promise<T>
      post: <T>(path: string, body?: any) => Promise<T>
      health: () => Promise<any>
      chat: (sessionId: string, message: string) => Promise<any>
      chatStream: (
        sessionId: string,
        message: string,
        handlers: {
          onDelta?: (t: string) => void
          onToolEvent?: (e: any) => void
          onFinal?: (f: { message: string; actions: any[]; tool_calls: number }) => void
          onError?: (err: any) => void
        }
      ) => EventSource
    }
  }
}
