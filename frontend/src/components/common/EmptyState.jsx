import { SearchX } from 'lucide-react'

export default function EmptyState({ title = 'Nothing here yet', description = 'Try changing your filters or check back later.' }) {
  return <div className="empty-state"><span className="empty-icon"><SearchX size={22} /></span><h3>{title}</h3><p>{description}</p></div>
}
