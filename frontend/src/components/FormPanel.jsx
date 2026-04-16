import { useState, useEffect } from 'react'
import { useSelector, useDispatch } from 'react-redux'
import axios from 'axios'
import { API_BASE, formatApiError } from '../apiBase'
import { resetForm, updateForm } from '../store/formSlice'

const INTERACTION_OPTIONS = ['Meeting', 'Call', 'Email', 'Virtual']

/** Assessment-style AI chips (display only; chat still drives real follow-up fields). */
const AI_SUGGESTED_FOLLOWUPS = [
  'Schedule follow-up meeting in 2 weeks',
  'Send OncoBoost Phase III PDF',
  'Add Dr. Sharma to advisory board invite list',
]

/** Same values the AI / backend use; shown as read-only “radios” (assessment-style). */
const SENTIMENT_CHOICES = [
  { value: 'Positive', emoji: '😊' },
  { value: 'Neutral', emoji: '😐' },
  { value: 'Negative', emoji: '😠' },
]

function sentimentMatches(formValue, choiceValue) {
  return (formValue || '').trim().toLowerCase() === choiceValue.toLowerCase()
}

/** Show like "07 : 36 PM" for read-only display (Redux keeps "07:36 PM"). */
function displayTime12(s) {
  if (!s || !String(s).trim()) return ''
  const m = String(s)
    .trim()
    .match(/^(\d{1,2}):(\d{2})\s*(AM|PM)$/i)
  if (!m) return s
  const hh = String(parseInt(m[1], 10)).padStart(2, '0')
  return `${hh} : ${m[2]} ${m[3].toUpperCase()}`
}

function materialsList(text) {
  if (!text || !text.trim()) return []
  return text
    .split(/\n|,/)
    .map((s) => s.trim())
    .filter(Boolean)
}

export default function FormPanel() {
  const form = useSelector((s) => s.form)
  const dispatch = useDispatch()
  const [saveStatus, setSaveStatus] = useState('')

  useEffect(() => {
    const t = (form.interactionType || '').trim()
    if (!t) return
    if (INTERACTION_OPTIONS.includes(t)) return
    const canon = INTERACTION_OPTIONS.find((o) => o.toLowerCase() === t.toLowerCase())
    dispatch(updateForm({ interactionType: canon || 'Meeting' }))
  }, [form.interactionType, dispatch])

  const interactionTypeValue = INTERACTION_OPTIONS.includes(form.interactionType)
    ? form.interactionType
    : 'Meeting'

  const handleSave = async () => {
    setSaveStatus('Saving…')
    try {
      await axios.post(`${API_BASE}/save`, {
        hcpName: form.hcpName,
        interactionType: form.interactionType,
        date: form.date,
        time: form.time,
        attendees: form.attendees,
        topicsDiscussed: form.topicsDiscussed,
        materialsShared: form.materialsShared,
        sentiment: form.sentiment,
        summary: form.summary,
        outcomes: form.outcomes,
        followUpActions: form.followUpActions,
      })
      setSaveStatus('Saved successfully.')
      dispatch(resetForm())
    } catch (err) {
      setSaveStatus(formatApiError(err))
    }
  }

  const items = materialsList(form.materialsShared)

  return (
    <section className="panel form-panel">
      <h1 className="panel-title">Log HCP Interaction</h1>

      <div className="form-panel-body">
        <div className="form-block">
          <div className="form-section form-section--tight">
            <h2 className="section-label">Interaction details</h2>
            <div className="row row-split">
            <label className="field">
              <span className="label-text">HCP Name</span>
              <input
                type="text"
                readOnly
                tabIndex={-1}
                className="input read-only"
                placeholder="Search or select HCP..."
                value={form.hcpName}
              />
            </label>
            <label className="field field-narrow">
              <span className="label-text">Interaction Type</span>
              <select
                className="input select-interaction-type"
                aria-label="Interaction type"
                value={interactionTypeValue}
                onChange={(e) =>
                  dispatch(updateForm({ interactionType: e.target.value }))
                }
              >
                {INTERACTION_OPTIONS.map((o) => (
                  <option key={o} value={o}>
                    {o}
                  </option>
                ))}
              </select>
            </label>
            </div>
            <div className="row row-split">
            <label className="field">
              <span className="label-text">Date</span>
              <div className="input-with-icon">
                <input
                  type="date"
                  readOnly
                  tabIndex={-1}
                  className="input read-only"
                  value={form.date}
                />
                <span className="input-icon" aria-hidden>
                  📅
                </span>
              </div>
            </label>
            <label className="field">
              <span className="label-text">Time</span>
              <div className="input-with-icon">
                <input
                  type="text"
                  readOnly
                  tabIndex={-1}
                  className="input read-only"
                  placeholder="--:--"
                  value={displayTime12(form.time)}
                />
                <span className="input-icon" aria-hidden>
                  🕐
                </span>
              </div>
            </label>
            </div>
            <label className="field">
            <span className="label-text">Attendees</span>
            <input
              type="text"
              readOnly
              tabIndex={-1}
              className="input read-only"
              placeholder="Enter names or search..."
              value={form.attendees}
            />
            </label>
          </div>
        </div>

        <div className="form-block">
          <label className="field field-topics">
            <span className="label-text">Topics Discussed</span>
            <div className="topics-shell">
              <textarea
                readOnly
                tabIndex={-1}
                className="input textarea read-only topics-textarea"
                placeholder="Enter key discussion points..."
                value={form.topicsDiscussed}
              />
              <span className="topics-mic" aria-hidden>
                🎤
              </span>
            </div>
          </label>
          <button type="button" className="voice-link" disabled>
            <span className="sparkle" aria-hidden>
              ✨
            </span>
            Summarize from Voice Note (Requires Consent)
          </button>
        </div>

        <div className="form-block">
          <div className="form-section materials-section">
          <h2 className="section-label materials-section-title">
            Materials Shared / Samples Distributed
          </h2>

          <div className="materials-sub">
            <div className="materials-sub-head">
              <span className="materials-sub-label">Materials Shared</span>
              <button type="button" className="btn-chip" disabled title="Search/Add">
                🔍 Search/Add
              </button>
            </div>
            <div
              className={
                items.length === 0
                  ? 'materials-box'
                  : 'materials-box materials-box--list'
              }
            >
              {items.length === 0 ? (
                <p className="muted">No materials added.</p>
              ) : (
                <ul className="materials-list">
                  {items.map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <div className="materials-sub materials-sub--samples">
            <div className="materials-sub-head">
              <span className="materials-sub-label">Samples Distributed</span>
              <button type="button" className="btn-chip" disabled title="Add sample">
                Add Sample
              </button>
            </div>
            <div className="materials-box">
              <p className="muted">No samples added.</p>
            </div>
          </div>
          </div>
        </div>

        <div className="form-block">
          <div className="form-section sentiment-section" role="group" aria-label="HCP sentiment">
          <h2 className="section-label">Observed / inferred HCP sentiment</h2>
          <p className="sentiment-hint">
            Filled by the AI assistant from your chat (read-only). Say e.g. “sentiment was
            positive” or “sentiment was negative” to change it.
          </p>
          <div className="sentiment-radios" role="radiogroup" aria-readonly="true">
            {SENTIMENT_CHOICES.map(({ value, emoji }) => {
              const on = sentimentMatches(form.sentiment, value)
              return (
                <div
                  key={value}
                  className={`sentiment-radio ${on ? 'sentiment-radio--selected' : ''}`}
                  role="radio"
                  aria-checked={on}
                  aria-disabled="true"
                >
                  <span className="sentiment-dot" aria-hidden />
                  <span className="sentiment-emoji" aria-hidden>
                    {emoji}
                  </span>
                  <span className="sentiment-label">{value}</span>
                </div>
              )
            })}
          </div>
          </div>
        </div>

        <div className="form-block">
        <label className="field field-outcomes">
          <span className="label-text">Outcomes</span>
          <textarea
            readOnly
            tabIndex={-1}
            className="input textarea read-only"
            placeholder="Key outcomes or agreements..."
            value={form.outcomes}
          />
        </label>
        </div>

        <div className="form-block">
        <label className="field field-followup-actions">
          <span className="label-text">Follow-up Actions</span>
          <textarea
            readOnly
            tabIndex={-1}
            className="input textarea read-only"
            placeholder="Enter next steps or tasks..."
            value={form.followUpActions}
          />
        </label>
        </div>

        <div className="form-block form-block--tail" aria-label="AI suggested follow-ups">
          <p className="ai-suggested-title">AI Suggested Follow-ups:</p>
          <ul className="ai-suggested-list">
            {AI_SUGGESTED_FOLLOWUPS.map((line) => (
              <li key={line}>
                <button
                  type="button"
                  className="ai-suggested-link"
                  disabled
                  title="Illustrative suggestions (use chat to log real follow-ups)"
                >
                  <span className="ai-suggested-plus" aria-hidden>
                    +
                  </span>
                  {line}
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className="form-footer">
        <div className="save-row">
          <button type="button" className="btn-primary" onClick={handleSave}>
            Save interaction
          </button>
          {saveStatus && <span className="save-status">{saveStatus}</span>}
        </div>
      </div>
    </section>
  )
}
