import { useState } from 'react'
import { Eye, EyeOff, LockKeyhole, ShieldCheck } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import ErrorMessage from '../components/common/ErrorMessage'

export default function Login() {
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()

  const submit = async (event) => {
    event.preventDefault()
    setError('')
    if (!identifier.trim() || !password) { setError('Enter your username or email and password.'); return }
    setBusy(true)
    try {
      await login(identifier.trim(), password)
      navigate(location.state?.from?.pathname || '/', { replace: true })
    } catch (err) {
      setError(err.userMessage || 'Login failed. Check your details and try again.')
    } finally { setBusy(false) }
  }

  return <main className="login-page"><div className="login-art"><div className="login-brand"><span className="brand-mark"><ShieldCheck size={21} /></span><span><strong>FaceTrack</strong><small>Attendance Suite</small></span></div><div className="login-art-copy"><div className="login-kicker">SCHOOL OPERATIONS</div><h1>Attendance, made clear.</h1><p>A calm, reliable workspace for the people who keep every school day moving.</p></div><div className="login-art-foot">Secure access for your school team</div></div><div className="login-panel"><form className="login-card" onSubmit={submit}><div className="login-icon"><LockKeyhole size={20} /></div><div className="eyebrow">WELCOME BACK</div><h2>Sign in to FaceTrack</h2><p className="login-subtitle">Use your school account to continue.</p><ErrorMessage message={error} /><label className="field-label" htmlFor="identifier">Username or email</label><input id="identifier" className="input" autoComplete="username" value={identifier} onChange={(event) => setIdentifier(event.target.value)} required placeholder="name@school.edu" /><label className="field-label" htmlFor="password">Password</label><div className="password-field"><input id="password" className="input" type={showPassword ? 'text' : 'password'} autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required placeholder="Enter your password" /><button type="button" className="password-toggle" onClick={() => setShowPassword((value) => !value)} aria-label={showPassword ? 'Hide password' : 'Show password'}>{showPassword ? <EyeOff size={18} /> : <Eye size={18} />}</button></div><button className="button button-primary login-submit" disabled={busy}>{busy ? <><span className="spinner spinner-light" /> Signing in…</> : 'Sign in'}</button><p className="login-note">Access is provided by your school administrator.</p></form></div></main>
}
