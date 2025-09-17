// import Versions from './components/Versions'
// import electronLogo from './assets/electron.svg'
import React, { useEffect, useState } from 'react'

function App(): React.JSX.Element {
  // const ipcHandle = (): void => window.electron.ipcRenderer.send('ping')
  const [status, setStatus] = useState('Starting...')
  const [out, setOut] = useState('')

  useEffect(() => {
    console.log(window);
    console.log('window.api:', window.api)
    console.log('window.electron:', window.electron)
    window.api.health().then((h:any) => setStatus(`Health: ${h.ok}`)).catch(e => setStatus(String(e)))
  }, [])

  return (
    <>
      <div style={{ padding: 24 }}>
        <h1>Anton AI</h1>
        <p>{status}</p>
        <button onClick={async () => setOut(JSON.stringify(await window.api.clickAt(200,200)))}>Click 200,200</button>
        <button onClick={async () => setOut(JSON.stringify(await window.api.typeText('Hello World')))}>Type</button>
        <button onClick={async () => setOut(JSON.stringify(await window.api.runAgent('click here')))}>Run Agent</button>
        <pre>{out}</pre>
      </div>
    </>
  )
}

export default App
