import { useEffect, useMemo, useState } from 'react'
import { ArrowLeft, Camera, Save, UserRound } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import PageHeader from '../components/common/PageHeader'
import Loading from '../components/common/Loading'
import ErrorMessage from '../components/common/ErrorMessage'
import { createStudent, getClassroomChoices, getStudentById, updateStudent, uploadStudentPhoto } from '../services/studentService'

const fresh = { student_code: '', first_name: '', middle_name: '', last_name: '', gender: '', date_of_birth: '', email: '', phone: '', address: '', classroom_id: '', status: 'active' }
const MAX_DATE = new Date().toISOString().slice(0, 10)

export default function StudentForm() {
  const { studentId } = useParams()
  const edit = Boolean(studentId)
  const navigate = useNavigate()
  const [form, setForm] = useState(fresh)
  const [classrooms, setClassrooms] = useState([])
  const [photo, setPhoto] = useState(null)
  const [preview, setPreview] = useState('')
  const [loading, setLoading] = useState(edit)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [photoError, setPhotoError] = useState('')

  useEffect(() => {
    let active = true
    getClassroomChoices().then((data) => active && setClassrooms(data)).catch(() => active && setClassrooms([]))
    if (edit) getStudentById(studentId).then((student) => {
      if (!active) return
      setForm({ ...fresh, ...student, date_of_birth: student.date_of_birth || '', classroom_id: student.classroom_id || '', email: student.email || '', phone: student.phone || '', address: student.address || '' })
    }).catch((err) => active && setError(err.userMessage || 'Student could not be loaded.')).finally(() => active && setLoading(false))
    return () => { active = false }
  }, [edit, studentId])
  useEffect(() => { if (!photo) { setPreview(''); return } const url = URL.createObjectURL(photo); setPreview(url); return () => URL.revokeObjectURL(url) }, [photo])

  const title = useMemo(() => edit ? 'Edit student' : 'Add student', [edit])
  const set = (key) => (event) => setForm((value) => ({ ...value, [key]: event.target.value }))
  const submit = async (event) => {
    event.preventDefault(); setError(''); setPhotoError('')
    if (!form.first_name.trim() || !form.last_name.trim() || !form.student_code.trim()) { setError('Student code, first name, and last name are required.'); return }
    if (photo && (!['image/jpeg', 'image/png'].includes(photo.type) || photo.size > 5 * 1024 * 1024)) { setPhotoError('Choose a JPG or PNG image up to 5 MiB.'); return }
    const payload = { ...form, student_code: form.student_code.trim(), first_name: form.first_name.trim(), middle_name: form.middle_name.trim() || null, last_name: form.last_name.trim(), gender: form.gender || null, date_of_birth: form.date_of_birth || null, email: form.email.trim() || null, phone: form.phone.trim() || null, address: form.address.trim() || null, classroom_id: form.classroom_id ? Number(form.classroom_id) : null }
    setBusy(true)
    try {
      const student = edit ? await updateStudent(studentId, payload) : await createStudent(payload)
      if (photo) {
        try { await uploadStudentPhoto(student.id, photo) }
        catch (err) { setPhotoError(err.userMessage || 'Student saved, but the photo upload failed.'); setBusy(false); return }
      }
      navigate(`/students/${student.id}`, { replace: true })
    } catch (err) { setError(err.userMessage || 'Student could not be saved.') }
    finally { setBusy(false) }
  }

  if (loading) return <Loading label="Loading student form" />
  return <>
    <PageHeader eyebrow="STUDENT DIRECTORY" title={title} description={edit ? 'Update the student profile and enrollment details.' : 'Create a student profile for the school directory.'} action={<Link className="button button-secondary" to={edit ? `/students/${studentId}` : '/students'}><ArrowLeft size={16} /> Cancel</Link>} />
    <form className="panel student-form" onSubmit={submit}>
      <ErrorMessage message={error} />{photoError && <ErrorMessage message={photoError} />}
      <div className="form-section"><div className="form-section-heading"><div className="eyebrow">IDENTITY</div><h2>Student information</h2></div><div className="form-grid">
        <Field label="Student code" required><input className="input" value={form.student_code} onChange={set('student_code')} maxLength="50" required /></Field>
        <Field label="First name" required><input className="input" value={form.first_name} onChange={set('first_name')} maxLength="100" required /></Field>
        <Field label="Middle name"><input className="input" value={form.middle_name || ''} onChange={set('middle_name')} maxLength="100" /></Field>
        <Field label="Last name" required><input className="input" value={form.last_name} onChange={set('last_name')} maxLength="100" required /></Field>
        <Field label="Gender"><select className="input" value={form.gender || ''} onChange={set('gender')}><option value="">Select gender</option><option>Female</option><option>Male</option><option>Other</option><option>Prefer not to say</option></select></Field>
        <Field label="Date of birth"><input className="input" type="date" value={form.date_of_birth || ''} onChange={set('date_of_birth')} max={MAX_DATE} /></Field>
      </div></div>
      <div className="form-section"><div className="form-section-heading"><div className="eyebrow">CONTACT</div><h2>Contact details</h2></div><div className="form-grid"><Field label="Email"><input className="input" type="email" value={form.email || ''} onChange={set('email')} maxLength="255" /></Field><Field label="Phone"><input className="input" type="tel" value={form.phone || ''} onChange={set('phone')} maxLength="30" /></Field><Field label="Classroom"><select className="input" value={form.classroom_id || ''} onChange={set('classroom_id')}><option value="">Unassigned</option>{classrooms.map((room) => <option key={room.id} value={room.id}>{room.label}</option>)}</select></Field><Field label="Status"><select className="input" value={form.status} onChange={set('status')}><option value="active">Active</option><option value="archived">Archived</option></select></Field><Field label="Address" wide><textarea className="input textarea" value={form.address || ''} onChange={set('address')} rows="3" /></Field></div></div>
      <div className="form-section"><div className="form-section-heading"><div className="eyebrow">PHOTO</div><h2>Student photo</h2></div><div className="photo-upload-row"><div className="photo-preview">{preview ? <img src={preview} alt="Selected student" /> : <UserRound size={25} />}</div><label className="button button-secondary upload-button"><Camera size={16} /> Choose image<input type="file" accept="image/jpeg,image/png" onChange={(event) => setPhoto(event.target.files?.[0] || null)} hidden /></label><span className="form-hint">JPG or PNG · up to 5 MiB</span></div></div>
      <div className="form-actions"><Link className="button button-secondary" to={edit ? `/students/${studentId}` : '/students'}>Cancel</Link><button className="button button-primary" disabled={busy}><Save size={16} />{busy ? 'Saving…' : 'Save student'}</button></div>
    </form>
  </>
}

function Field({ label, required, wide, children }) { return <label className={`form-field ${wide ? 'form-field-wide' : ''}`}><span>{label}{required && <b> *</b>}</span>{children}</label> }
