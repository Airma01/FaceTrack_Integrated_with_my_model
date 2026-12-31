import { AlertTriangle, X } from 'lucide-react'

export default function ConfirmDialog({ open, title, description, confirmLabel = 'Confirm', busy = false, onCancel, onConfirm }) {
  if (!open) return null
  return <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onCancel()}>
    <section className="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="dialog-title">
      <button className="icon-button dialog-close" aria-label="Close" onClick={onCancel}><X size={18} /></button>
      <span className="dialog-warning"><AlertTriangle size={22} /></span>
      <h2 id="dialog-title">{title}</h2><p>{description}</p>
      <div className="dialog-actions"><button className="button button-secondary" onClick={onCancel} disabled={busy}>Cancel</button><button className="button button-danger" onClick={onConfirm} disabled={busy}>{busy ? 'Saving…' : confirmLabel}</button></div>
    </section>
  </div>
}
