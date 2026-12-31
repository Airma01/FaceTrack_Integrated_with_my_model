import { useCallback, useEffect, useState } from 'react'
import { ArrowDown, ArrowLeft, Plus, Search, SlidersHorizontal, UserRound } from 'lucide-react'
import { Link } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import Loading from '../components/common/Loading'
import ErrorMessage from '../components/common/ErrorMessage'
import EmptyState from '../components/common/EmptyState'
import ConfirmDialog from '../components/common/ConfirmDialog'
import { useAuth } from '../context/AuthContext'
import { getClassroomChoices, getStudents, updateStudentStatus } from '../services/studentService'

export default function Students() {
  const { user } = useAuth()
  const [result, setResult] = useState({ items: [], total: 0, limit: 10, offset: 0 })
  const [classrooms, setClassrooms] = useState([])
  const [q, setQ] = useState('')
  const [search, setSearch] = useState('')
  const [classroomId, setClassroomId] = useState('')
  const [status, setStatus] = useState('active')
  const [page, setPage] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [archiving, setArchiving] = useState(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const params = { limit: 10, offset: page * 10, status }
      if (search) params.q = search
      if (classroomId) params.classroom_id = classroomId
      setResult(await getStudents(params))
    } catch (err) { setError(err.userMessage || 'Student records could not be loaded.') }
    finally { setLoading(false) }
  }, [page, status, search, classroomId])
  useEffect(() => { load() }, [load])
  useEffect(() => { getClassroomChoices().then(setClassrooms).catch(() => setClassrooms([])) }, [])

  const submitSearch = (event) => { event.preventDefault(); setPage(0); setSearch(q.trim()) }
  const archiveStudent = async () => {
    if (!archiving) return
    setBusy(true)
    try { await updateStudentStatus(archiving.id, 'archived'); setArchiving(null); await load() }
    catch (err) { setError(err.userMessage || 'Student could not be archived.') }
    finally { setBusy(false) }
  }
  const fullName = (student) => [student.first_name, student.middle_name, student.last_name].filter(Boolean).join(' ')
  const pages = Math.max(1, Math.ceil(result.total / 10))

  return <>
    <PageHeader eyebrow="SCHOOL DIRECTORY" title="Students" description="Search and manage student profiles and enrollment details." action={user?.role === 'admin' && <Link className="button button-primary" to="/students/new"><Plus size={17} /> Add student</Link>} />
    <section className="panel students-panel">
      <div className="student-toolbar"><form className="search-form" onSubmit={submitSearch}><Search size={17} /><input aria-label="Search students" placeholder="Search name or student code" value={q} onChange={(event) => setQ(event.target.value)} /><button className="button button-secondary button-small">Search</button></form><div className="filter-group"><SlidersHorizontal size={17} /><select aria-label="Filter classroom" value={classroomId} onChange={(event) => { setClassroomId(event.target.value); setPage(0) }}><option value="">All classrooms</option>{classrooms.map((room) => <option value={room.id} key={room.id}>{room.label}</option>)}</select><select aria-label="Filter status" value={status} onChange={(event) => { setStatus(event.target.value); setPage(0) }}><option value="active">Active students</option><option value="archived">Archived</option><option value="">All statuses</option></select></div></div>
      <ErrorMessage message={error} onRetry={load} />
      {loading ? <Loading label="Loading students" /> : result.items.length === 0 ? <EmptyState title="No students found" description="Try a different search or adjust the filters." /> : <>
        <div className="table-wrap"><table className="data-table"><thead><tr><th>Student</th><th>Student code</th><th>Gender</th><th>Classroom</th><th>Email</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr></thead><tbody>{result.items.map((student) => <tr key={student.id}><td><Link className="student-cell" to={`/students/${student.id}`}><span className="student-avatar"><UserRound size={17} /></span><span><strong>{fullName(student)}</strong><small>Student profile</small></span></Link></td><td className="code-cell">{student.student_code}</td><td>{student.gender || '—'}</td><td>{student.classroom ? `${student.classroom.class_name} · ${student.classroom.section}` : 'Unassigned'}</td><td>{student.email || '—'}</td><td><span className={`status-badge status-${student.status}`}>{student.status}</span></td><td>{user?.role === 'admin' && student.status === 'active' && <button className="row-action" onClick={() => setArchiving(student)}>Archive</button>}</td></tr>)}</tbody></table></div>
        <div className="table-footer"><span>Showing {result.offset + 1}–{Math.min(result.offset + result.items.length, result.total)} of {result.total} students</span><div className="pagination"><button className="button button-secondary button-small" disabled={page === 0} onClick={() => setPage((value) => value - 1)}><ArrowLeft size={14} /> Previous</button><span>Page {page + 1} of {pages}</span><button className="button button-secondary button-small" disabled={page + 1 >= pages} onClick={() => setPage((value) => value + 1)}>Next <ArrowDown size={14} /></button></div></div>
      </>}
    </section>
    <ConfirmDialog open={Boolean(archiving)} title="Archive this student?" description={`The profile for ${archiving ? fullName(archiving) : ''} will be archived. Historical attendance remains available.`} confirmLabel="Archive student" busy={busy} onCancel={() => setArchiving(null)} onConfirm={archiveStudent} />
  </>
}
