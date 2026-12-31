import { Construction } from 'lucide-react'
import PageHeader from '../components/common/PageHeader'

export default function Placeholder({ title, description }) {
  return <><PageHeader eyebrow="WORKSPACE" title={title} description={description} /><section className="panel placeholder-card"><span className="placeholder-icon"><Construction size={22} /></span><h2>{title} tools are coming later</h2><p>This section is reserved in the workspace while the next stage is being built.</p></section></>
}
