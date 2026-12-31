import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, CalendarDays, Mail, MapPin, Pencil, Phone, ScanFace, UserRound } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import Loading from '../components/common/Loading'
import ErrorMessage from '../components/common/ErrorMessage'
import { useAuth } from '../context/AuthContext'
import { getStudentById, getStudentPhoto } from '../services/studentService'

export default function StudentDetails() {
  const { studentId } = useParams()
  const { user } = useAuth()
  const navigate = useNavigate()
  const [student, setStudent] = useState(null)
  const [photoUrl, setPhotoUrl] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const value = await getStudentById(studentId)
      setStudent(value)
      try {
        const blob = await getStudentPhoto(studentId)
        setPhotoUrl(URL.createObjectURL(blob))
      } catch { setPhotoUrl('') }
    } catch (err) { setError(err.userMessage || 'Student profile could not be loaded.') }
    finally { setLoading(false) }
  }, [studentId])
  useEffect(() => { load() }, [load])
  useEffect(() => () => { if (photoUrl) URL.revokeObjectURL(photoUrl) }, [photoUrl])
  if (loading) return <Loading label="Loading student profile" />
  if (error) return <><ErrorMessage message={error} onRetry={load} /><Link className="button button-secondary" to="/students"><ArrowLeft size={16} /> Back to students</Link></>
  if (!student) return null
  const fullName = [student.first_name, student.middle_name, student.last_name].filter(Boolean).join(' ')
  return <>
    <PageHeader eyebrow="STUDENT PROFILE" title={fullName} description={`Student code ${student.student_code}`} action={<div className="button-row"><button className="button button-secondary" onClick={() => navigate('/students')}><ArrowLeft size={16} /> Back</button>{['admin', 'teacher'].includes(user?.role) && <Link className="button button-secondary" to={`/students/${student.id}/face-enrollment`}><ScanFace size={16} /> Face enrollment</Link>}{user?.role === 'admin' && <Link className="button button-primary" to={`/students/${student.id}/edit`}><Pencil size={16} /> Edit student</Link>}</div>} />
    <div className="detail-layout"><section className="panel profile-card"><div className="profile-photo">{photoUrl ? <img src={photoUrl} alt={`${fullName} profile`} /> : <UserRound size={38} />}</div><h2>{fullName}</h2><span className={`status-badge status-${student.status}`}>{student.status}</span><div className="profile-divider" /><div className="profile-meta"><span>Student code</span><strong>{student.student_code}</strong></div><div className="profile-meta"><span>Classroom</span><strong>{student.classroom ? `${student.classroom.class_name} · ${student.classroom.section}` : 'Unassigned'}</strong></div><div className="profile-meta"><span>Enrollment date</span><strong>{new Date(student.created_at).toLocaleDateString()}</strong></div></section>
      <section className="panel detail-info"><div className="panel-heading"><div><div className="eyebrow">PROFILE DETAILS</div><h2>Personal information</h2></div></div><div className="info-grid"><Info label="First name" value={student.first_name} /><Info label="Middle name" value={student.middle_name} /><Info label="Last name" value={student.last_name} /><Info label="Gender" value={student.gender} /><Info label="Date of birth" value={student.date_of_birth ? new Date(`${student.date_of_birth}T00:00:00`).toLocaleDateString() : null} icon={<CalendarDays size={15} />} /><Info label="Email address" value={student.email} icon={<Mail size={15} />} /><Info label="Phone" value={student.phone} icon={<Phone size={15} />} /><Info label="Address" value={student.address} icon={<MapPin size={15} />} /></div></section></div>
  </>
}

function Info({ label, value, icon }) {
  return <div className="info-item"><span>{icon}{label}</span><strong>{value || 'Not provided'}</strong></div>
}
