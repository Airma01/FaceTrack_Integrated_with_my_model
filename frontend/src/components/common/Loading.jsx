export default function Loading({ label = 'Loading' }) {
  return <div className="state-panel" role="status"><span className="spinner" />{label}…</div>
}
