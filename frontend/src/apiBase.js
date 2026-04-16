/**
 * API base path.
 * - Dev (npm run dev): `/api` → Vite proxies to FastAPI (same origin = no CORS issues).
 * - Prod / preview: set VITE_API_URL in frontend/.env, or defaults to direct backend URL.
 */
export const API_BASE =
  import.meta.env.VITE_API_URL ||
  (import.meta.env.DEV ? '/api' : 'http://127.0.0.1:8000')

export function formatApiError(err) {
  const res = err.response
  const detail = res?.data?.detail
  if (typeof detail === 'string' && detail.length) return detail
  if (Array.isArray(detail))
    return (
      detail
        .map((d) =>
          typeof d === 'object' && d !== null
            ? d.msg || JSON.stringify(d)
            : String(d),
        )
        .join('; ') || `HTTP ${res?.status}`
    )
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    const msg = detail.msg || detail.message
    if (typeof msg === 'string' && msg.length) return msg
  }
  if (res?.status === 401)
    return 'Unauthorized (401). Check GROQ_API_KEY in backend/.env and restart the API.'
  if (res?.status && res.status >= 500)
    return typeof detail === 'string' ? detail : `Server error (${res.status}). Check API terminal logs.`
  if (err.code === 'ERR_NETWORK' || err.message === 'Network Error') {
    const hint =
      import.meta.env.DEV
        ? 'Start the API: cd backend → .\\.venv\\Scripts\\Activate.ps1 → python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload --reload-exclude ".venv"'
        : `Set VITE_API_URL in frontend/.env to your API (currently ${API_BASE}).`
    return `Cannot reach the API (${import.meta.env.DEV ? 'via dev proxy to http://127.0.0.1:8000' : API_BASE}). ${hint}`
  }
  return err.message || 'Request failed.'
}
