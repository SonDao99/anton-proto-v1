import React from 'react'
import Chat from '@/components/Chat'

function App(): React.JSX.Element {
  return (
    <div className="h-screen w-screen bg-background text-foreground">
      <Chat />
    </div>
  )
}

export default App
