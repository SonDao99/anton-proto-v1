import * as electron from 'electron'
import { join } from 'path'
import icon from '../../resources/icon.png?asset'
import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'

let pyProc: ReturnType<typeof spawn> | null = null

// async function startPython() {
//   const py = process.platform === 'win32' ? 'python' : 'python3'
//   pyProc = spawn(py, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '3100'], {
//     cwd: join(process.cwd(), 'python'),
//     stdio: 'inherit',
//     env: { ...process.env },
//   })
// }

function startPython() {
  const pyDir = join(__dirname, '../../python')
  const winVenv = join(pyDir, '.venv', 'Scripts', 'python.exe')
  const nixVenv = join(pyDir, '.venv', 'bin', 'python')

  let interpreter = existsSync(winVenv) ? winVenv : existsSync(nixVenv) ? nixVenv : null
  if (!interpreter) {
    // fallback to generic python if no venv found (last resort)
    interpreter = process.platform === 'win32' ? 'python' : 'python3'
  }

  const child = spawn(
    interpreter,
    ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '3100', '--reload'],
    { cwd: pyDir, stdio: 'inherit', env: { ...process.env } }
  )

  child.on('exit', (code) => {
    console.log('[python] exited with code', code)
  })

  return child
}

function createWindow(): void {
  // Create the browser window.
  const mainWindow = new electron.BrowserWindow({
    width: 900,
    height: 670,
    show: false,
    autoHideMenuBar: true,
    ...(process.platform === 'linux' ? { icon } : {}),
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      webSecurity: true,
      webviewTag: false,
      devTools: true
    }
  })

  mainWindow.on('ready-to-show', () => {
    mainWindow.show()
  })

  mainWindow.webContents.setWindowOpenHandler((details) => {
    electron.shell.openExternal(details.url)
    return { action: 'deny' }
  })

  // HMR for renderer base on electron-vite cli.
  // Load the remote URL for development or the local html file for production.
  if (!electron.app.isPackaged && process.env['ELECTRON_RENDERER_URL']) {
    mainWindow.loadURL(process.env['ELECTRON_RENDERER_URL'])
  } else {
    mainWindow.loadFile(join(__dirname, '../renderer/index.html'))
  }
}

// This method will be called when Electron has finished
// initialization and is ready to create browser windows.
// Some APIs can only be used after this event occurs.
electron.app.whenReady().then(async () => {
  // Set electron.app user model id for windows
  electron.app.setAppUserModelId('com.electron')

  // Default open or close DevTools by F12 in development
  // and ignore CommandOrControl + R in production.
  // electron.app.on('browser-window-created', (_, window) => {
  //   // Manually handle shortcuts if needed
  // })

  // IPC test
  electron.ipcMain.on('ping', (event) => {
    // Validate sender to prevent unauthorized access
    if (
      event.senderFrame &&
      (event.senderFrame.url.startsWith('file://') ||
        (!electron.app.isPackaged &&
          event.senderFrame.url.startsWith(process.env['ELECTRON_RENDERER_URL'] || '')))
    ) {
      console.log('pong')
    } else {
      console.warn('Unauthorized IPC ping attempt')
    }
  })

  pyProc = startPython()
  createWindow()

  electron.app.on('activate', function () {
    // On macOS it's common to re-create a window in the electron.app when the
    // dock icon is clicked and there are no other windows open.
    if (electron.BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

// Quit when all windows are closed, except on macOS. There, it's common
// for electron.applications and their menu bar to stay active until the user quits
// explicitly with Cmd + Q.
electron.app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    electron.app.quit()
  }
})

electron.app.on('before-quit', () => {
  try {
    pyProc?.kill()
  } catch {}
})

// In this file you can include the rest of your electron.app's specific main process
// code. You can also put them in separate files and require them here.
