import FormPanel from './components/FormPanel'
import ChatPanel from './components/ChatPanel'

export default function App() {
  return (
    <div className="app-shell">
      <div className="split">
        <FormPanel />
        <ChatPanel />
      </div>
    </div>
  )
}
