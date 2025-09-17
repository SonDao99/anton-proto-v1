import { ElectronAPI } from '@electron-toolkit/preload'

declare global {
  interface Window {
    electron: ElectronAPI
    api: {
      get: <T>(path: string) => Promise<T>
      post: <T>(path: string, body?: any) => Promise<T>
      health: () => Promise<any>
      clickAt: (x: number, y: number) => Promise<any>
      typeText: (text: string) => Promise<any>
      runAgent: (message: string) => Promise<any>
    }
  }
}
