import { useState, useRef, useEffect, Fragment } from 'react'
import { useSelector, useDispatch } from 'react-redux'
import axios from 'axios'
import { API_BASE, formatApiError } from '../apiBase'
import { updateForm } from '../store/formSlice'

/** Renders `**bold**` segments for assessment-style assistant lines. */
function formatBoldSegments(text) {
  if (!text) return null
  const parts = text.split(/(\*\*[^*]+\*\*)/g)
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={i}>{part.slice(2, -2)}</strong>
    }
    return part ? <Fragment key={i}>{part}</Fragment> : null
  })
}

export default function ChatPanel() {
  const form = useSelector((s) => s.form)
  const dispatch = useDispatch()
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState([])
  const [sending, setSending] = useState(false)
  const listRef = useRef(null)

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight })
  }, [messages])

  const sendMessage = async () => {
    const text = input.trim()
    if (!text || sending) return
    setInput('')
    setMessages((m) => [...m, { role: 'user', text }])
    setSending(true)
    try {
      const { data } = await axios.post(`${API_BASE}/chat`, {
        message: text,
        currentForm: form,
      })
      if (
        data.fields &&
        typeof data.fields === 'object' &&
        !Array.isArray(data.fields) &&
        Object.keys(data.fields).length > 0
      ) {
        dispatch(updateForm(data.fields))
      }
      const variant =
        data.assistant_variant === 'success' ? 'success' : undefined
      setMessages((m) => [
        ...m,
        {
          role: 'assistant',
          text: data.message || '(no message)',
          variant,
        },
      ])
    } catch (err) {
      setMessages((m) => [
        ...m,
        { role: 'assistant', text: formatApiError(err) },
      ])
    } finally {
      setSending(false)
    }
  }

  const onKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  return (
    <section className="panel chat-panel">
      <div className="chat-panel-top">
        <header className="chat-header">
          <span className="chat-emoji" aria-hidden>
            🤖
          </span>
          <div>
            <h2 className="chat-title">AI Assistant</h2>
            <p className="chat-sub">Log Interaction details here via chat</p>
          </div>
        </header>

        <div className="hint-bubble">
          Log interaction details here (e.g., &apos;Met Dr. Smith, discussed
          Product-X efficacy, positive sentiment, shared brochure&apos;) or ask
          for help.
        </div>
      </div>

      <div className="chat-messages" ref={listRef}>
        {messages.map((msg, i) => {
          const isSuccess = msg.role === 'assistant' && msg.variant === 'success'
          return (
            <div
              key={i}
              className={
                msg.role === 'user'
                  ? 'chat-bubble user'
                  : isSuccess
                    ? 'chat-bubble assistant success'
                    : 'chat-bubble assistant'
              }
            >
              {isSuccess ? (
                <div className="success-bubble-inner">
                  <span className="success-check" aria-hidden>
                    ✓
                  </span>
                  <div className="success-text">
                    {formatBoldSegments(msg.text)}
                  </div>
                </div>
              ) : msg.role === 'assistant' &&
                /\*\*[^*]+\*\*/.test(msg.text) ? (
                <div className="assistant-rich-text">
                  {formatBoldSegments(msg.text)}
                </div>
              ) : (
                msg.text
              )}
            </div>
          )
        })}
      </div>

      <div className="chat-input-row">
        <textarea
          className="chat-textarea"
          rows={2}
          placeholder="Describe Interaction..."
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={onKeyDown}
          disabled={sending}
        />
        <button
          type="button"
          className="log-btn"
          onClick={sendMessage}
          disabled={sending}
          aria-label="Log interaction via AI"
        >
          <span className="log-btn-a">A</span>
          <span className="log-btn-label">Log</span>
        </button>
      </div>
    </section>
  )
}
