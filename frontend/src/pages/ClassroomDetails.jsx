import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, Pencil, Search, UsersRound } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import Loading from '../components/common/Loading'
import ErrorMessage from '../components/common/ErrorMessage'
import { useAuth } from '../context/AuthContext'
import { assignClassroomTeacher, getClassroom, listClassroomStudents, listTeachers } from '../services/classroomService'
import { searchStudents, updateStudent } from '../services/studentService'

export default function ClassroomDetails() {
  const { classroomId } = useParams(); const { user } = useAuth()
  const [room, setRoom] = useState(null); const [students, setStudents] = useState([]); const [total, setTotal] = useState(0); const [teachers, setTeachers] = useState([]); const [teacherId, setTeacherId] = useState('')
  const [loading, setLoading] = useState(true); const [error, setError] = useState(''); const [saving, setSaving] = useState(false)
  const [studentQuery, setStudentQuery] = useState(''); const [candidates, setCandidates] = useState([]); const [candidateId, setCandidateId] = useState('')
  const [candidateLoading, setCandidateLoading] = useState(false); const [assignmentSaving, setAssignmentSaving] = useState(false); const [assignmentNotice, setAssignmentNotice] = useState('')
  const load = useCallback(async () => { setLoading(true); setError(''); try { const [r, s] = await Promise.all([getClassroom(classroomId), listClassroomStudents(classroomId, { limit: 100 })]); setRoom(r); setTeacherId(r.teacher_id || ''); setStudents(s.items); setTotal(s.total); if (user?.role === 'admin') setTeachers(await listTeachers()) } catch (e) { setError(e.userMessage || 'Classroom could not be loaded.') } finally { setLoading(false) } }, [classroomId, user?.role])
  useEffect(() => { load() }, [load])
  const assign = async () => { setSaving(true); setError(''); try { setRoom(await assignClassroomTeacher(classroomId, teacherId ? Number(teacherId) : null)) } catch (e) { setError(e.userMessage || 'Teacher assignment failed.') } finally { setSaving(false) } }
  const findStudents = async (event) => {
    event.preventDefault()
    if (!studentQuery.trim()) { setCandidates([]); setCandidateId(''); return }
    setCandidateLoading(true); setError(''); setAssignmentNotice('')
    try {
      const result = await searchStudents(studentQuery.trim(), { status: 'active', limit: 50 })
      const eligible = (result.items || []).filter((student) => student.status === 'active' && student.classroom_id !== Number(classroomId))
      setCandidates(eligible)
      setCandidateId(eligible.length ? String(eligible[0].id) : '')
      if (!eligible.length) setAssignmentNotice('No matching active students need assignment to this classroom.')
    } catch (requestError) { setError(requestError.userMessage || 'Students could not be searched.') }
    finally { setCandidateLoading(false) }
  }
  const assignStudent = async (event) => {
    event.preventDefault()
    const student = candidates.find((candidate) => String(candidate.id) === String(candidateId))
    if (!student) return
    setAssignmentSaving(true); setError(''); setAssignmentNotice('')
    try {
      await updateStudent(student.id, { classroom_id: Number(classroomId) })
      setAssignmentNotice(`${student.first_name} ${student.last_name} was assigned to this classroom.`)
      setCandidateId('')
      setCandidates((items) => items.filter((candidate) => candidate.id !== student.id))
      await load()
    } catch (requestError) { setError(requestError.userMessage || 'Student could not be assigned to this classroom.') }
    finally { setAssignmentSaving(false) }
  }
  if (loading) return <Loading label="Loading classroom" />
  if (error && !room) return <ErrorMessage message={error} onRetry={load} />
  if (!room) return null
  return <><PageHeader eyebrow="CLASSROOM DETAILS" title={`${room.class_name} · ${room.section}`} description={`${room.academic_year}${room.room_number ? ` · Room ${room.room_number}` : ''}`} action={<div className="button-row"><Link className="button button-secondary" to="/classrooms"><ArrowLeft size={15} /> Classrooms</Link>{user?.role === 'admin' && <Link className="button button-primary" to={`/classrooms/${room.id}/edit`}><Pencil size={15} /> Edit classroom</Link>}</div>} />{error && <ErrorMessage message={error} />}<div className="detail-layout classroom-detail-layout"><section className="panel"><div className="panel-heading"><div><div className="eyebrow">CLASSROOM</div><h2>Information</h2></div><span className={`status-badge ${room.is_active ? 'status-active' : 'status-archived'}`}>{room.is_active ? 'Active' : 'Inactive'}</span></div><div className="info-grid"><Info label="Class" value={room.class_name} /><Info label="Section" value={room.section} /><Info label="Academic year" value={room.academic_year} /><Info label="Room" value={room.room_number} /><Info label="Assigned teacher" value={room.teacher?.full_name} /><Info label="Students" value={total} /></div>{user?.role === 'admin' && <div className="teacher-assign"><label className="form-field"><span>Assign teacher</span><select className="input" value={teacherId} onChange={(e) => setTeacherId(e.target.value)}><option value="">Unassigned</option>{teachers.map((t) => <option key={t.id} value={t.id}>{t.full_name}</option>)}</select></label><button className="button button-secondary" disabled={saving} onClick={assign}>{saving ? 'Saving…' : 'Save teacher'}</button></div>}</section><section className="panel students-panel"><div className="panel-heading"><div><div className="eyebrow">ROSTER</div><h2>Students <small className="muted-count">{total}</small></h2></div><UsersRound size={18} color="#8693a5" /></div>{user?.role === 'admin' && room.is_active && <div className="roster-assignment"><form className="roster-search" onSubmit={findStudents}><label className="form-field"><span>Find a student to assign</span><input className="input" value={studentQuery} onChange={(event) => setStudentQuery(event.target.value)} placeholder="Name or student code" /></label><button className="button button-secondary" disabled={candidateLoading || !studentQuery.trim()}><Search size={15} />{candidateLoading ? 'Searching…' : 'Search'}</button></form>{candidates.length > 0 && <form className="roster-search" onSubmit={assignStudent}><label className="form-field"><span>Student and current classroom</span><select className="input" value={candidateId} onChange={(event) => setCandidateId(event.target.value)}>{candidates.map((candidate) => <option value={candidate.id} key={candidate.id}>{candidate.first_name} {candidate.last_name} · {candidate.student_code} · {candidate.classroom ? `${candidate.classroom.class_name} ${candidate.classroom.section}` : 'Unassigned'}</option>)}</select></label><button className="button button-primary" disabled={assignmentSaving || !candidateId}>{assignmentSaving ? 'Assigning…' : 'Assign student'}</button></form>}<p className="form-hint">Assignments update the student’s classroom. Attendance and face records remain attached to the student.</p>{assignmentNotice && <p className="assignment-notice" role="status">{assignmentNotice}</p>}</div>}{user?.role === 'admin' && !room.is_active && <p className="form-hint roster-inactive-note">Activate this classroom before assigning students.</p>}{students.length ? <div className="table-wrap"><table className="data-table"><thead><tr><th>STUDENT</th><th>CODE</th><th>STATUS</th><th></th></tr></thead><tbody>{students.map((s) => <tr key={s.id}><td>{s.first_name} {s.last_name}</td><td>{s.student_code}</td><td><span className={`status-badge status-${s.status}`}>{s.status}</span></td><td><Link className="row-link" to={`/students/${s.id}`}>Profile</Link></td></tr>)}</tbody></table></div> : <div className="empty-state"><h3>No students assigned</h3><p>Students assigned to this classroom will appear here.</p></div>}</section></div></>
}
function Info({ label, value }) { return <div className="info-item"><span>{label}</span><strong>{value || 'Not provided'}</strong></div> }
