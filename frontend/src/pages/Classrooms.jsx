import { useCallback, useEffect, useState } from 'react'
import { BookOpenCheck, ChevronLeft, ChevronRight, Plus, Search } from 'lucide-react'
import { Link } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import Loading from '../components/common/Loading'
import ErrorMessage from '../components/common/ErrorMessage'
import { useAuth } from '../context/AuthContext'
import { listClassrooms, setClassroomActive } from '../services/classroomService'

export default function Classrooms() {
  const { user } = useAuth()
  const [items, setItems] = useState([]); const [total, setTotal] = useState(0); const [offset, setOffset] = useState(0)
  const [q, setQ] = useState(''); const [year, setYear] = useState(''); const [active, setActive] = useState('')
  const [loading, setLoading] = useState(true); const [error, setError] = useState('')
  const limit = 12
  const load = useCallback(async () => {
    setLoading(true); setError('')
    try { const data = await listClassrooms({ q: q || undefined, academic_year: year || undefined, active: active === '' ? undefined : active === 'true', limit, offset }); setItems(data.items); setTotal(data.total) }
    catch (e) { setError(e.userMessage || 'Classrooms could not be loaded.') } finally { setLoading(false) }
  }, [q, year, active, offset])
  useEffect(() => { load() }, [load])
  const toggle = async (room) => { const next = !room.is_active; if (!window.confirm(`${next ? 'Activate' : 'Deactivate'} ${room.class_name} · ${room.section}?`)) return; try { await setClassroomActive(room.id, next); await load() } catch (e) { setError(e.userMessage || 'Status could not be updated.') } }
  const years = [...new Set(items.map((x) => x.academic_year))]
  return <>
    <PageHeader eyebrow="SCHOOL ORGANIZATION" title="Classrooms" description="Manage classes, sections and assigned teachers." action={user?.role === 'admin' && <Link className="button button-primary" to="/classrooms/new"><Plus size={16} /> Add classroom</Link>} />
    <section className="panel students-panel"><div className="student-toolbar"><label className="search-form"><Search size={15} /><input aria-label="Search classrooms" placeholder="Search class or section" value={q} onChange={(e) => { setQ(e.target.value); setOffset(0) }} /></label><div className="filter-group"><select aria-label="Academic year" value={year} onChange={(e) => { setYear(e.target.value); setOffset(0) }}><option value="">All years</option>{years.map((v) => <option key={v}>{v}</option>)}</select><select aria-label="Classroom status" value={active} onChange={(e) => { setActive(e.target.value); setOffset(0) }}><option value="">All status</option><option value="true">Active</option><option value="false">Inactive</option></select></div></div>
      {error && <ErrorMessage message={error} onRetry={load} />}{loading ? <Loading label="Loading classrooms" /> : items.length === 0 ? <div className="empty-state"><span className="empty-icon"><BookOpenCheck size={20} /></span><h3>No classrooms found</h3><p>Try a different search or add a classroom.</p></div> : <><div className="table-wrap"><table className="data-table"><thead><tr><th>CLASSROOM</th><th>ACADEMIC YEAR</th><th>ROOM</th><th>TEACHER</th><th>STUDENTS</th><th>STATUS</th><th>ACTIONS</th></tr></thead><tbody>{items.map((room) => <tr key={room.id}><td><Link className="table-link" to={`/classrooms/${room.id}`}><strong>{room.class_name} · {room.section}</strong></Link></td><td>{room.academic_year}</td><td>{room.room_number || '—'}</td><td>{room.teacher?.full_name || 'Unassigned'}</td><td>{room.student_count ?? 'View'}</td><td><span className={`status-badge ${room.is_active ? 'status-active' : 'status-archived'}`}>{room.is_active ? 'Active' : 'Inactive'}</span></td><td><div className="inline-actions"><Link className="row-link" to={`/classrooms/${room.id}`}>Details</Link>{user?.role === 'admin' && <><Link className="row-link" to={`/classrooms/${room.id}/edit`}>Edit</Link><button className="row-action" onClick={() => toggle(room)}>{room.is_active ? 'Deactivate' : 'Activate'}</button></>}</div></td></tr>)}</tbody></table></div><div className="table-footer"><span>{total} classroom{total === 1 ? '' : 's'}</span><div className="pagination"><button className="button button-secondary button-small" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))}><ChevronLeft size={14} /> Previous</button><span>{total ? offset + 1 : 0}–{Math.min(total, offset + items.length)} of {total}</span><button className="button button-secondary button-small" disabled={offset + limit >= total} onClick={() => setOffset(offset + limit)}>Next <ChevronRight size={14} /></button></div></div></>}</section>
  </>
}
