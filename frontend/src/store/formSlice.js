import { createSlice } from '@reduxjs/toolkit'

/** Local calendar date for <input type="date"> (YYYY-MM-DD). */
function isoDateLocal() {
  const d = new Date()
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

/** Local time as 12-hour with AM/PM (e.g. 07:36 PM). */
function twelveHourTimeLocal() {
  const d = new Date()
  let h = d.getHours()
  const m = d.getMinutes()
  const ampm = h >= 12 ? 'PM' : 'AM'
  h = h % 12
  if (h === 0) h = 12
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')} ${ampm}`
}

/** Fresh defaults whenever the app loads or after a successful save. */
function createInitialForm() {
  return {
    hcpName: '',
    interactionType: 'Meeting',
    date: isoDateLocal(),
    time: twelveHourTimeLocal(),
    attendees: '',
    topicsDiscussed: '',
    materialsShared: '',
    sentiment: '',
    summary: '',
    outcomes: '',
    followUpActions: '',
  }
}

const formSlice = createSlice({
  name: 'form',
  initialState: createInitialForm(),
  reducers: {
    updateForm(state, action) {
      Object.assign(state, action.payload)
    },
    resetForm() {
      return createInitialForm()
    },
  },
})

export const { updateForm, resetForm } = formSlice.actions
export default formSlice.reducer
