import { useState } from 'react'
import { NavLink } from 'react-router-dom'
import { BarChart3, BookOpenCheck, CalendarCheck2, ChevronLeft, GraduationCap, LayoutDashboard, LogOut, Settings, ShieldCheck, UsersRound, Camera, ClipboardCheck } from 'lucide-react'
import { useAuth } from '../../context/AuthContext'

const links = [
  { label: 'Dashboard', to: '/', icon: LayoutDashboard },
  { label: 'Students', to: '/students', icon: GraduationCap },
  { label: 'Classrooms', to: '/classrooms', icon: BookOpenCheck },
  { label: 'Attendance sessions', to: '/attendance', icon: CalendarCheck2 },
  { label: 'Live attendance', to: '/live-attendance', icon: Camera, roles: ['admin', 'teacher'] },
  { label: 'Manual attendance', to: '/manual-attendance', icon: ClipboardCheck },
  { label: 'Reports', to: '/reports', icon: BarChart3 },
  { label: 'Users', to: '/users', icon: UsersRound, admin: true },
  { label: 'Settings', to: '/settings', icon: Settings },
]

export default function Sidebar({ open, onClose }) {
  const { user, logout } = useAuth()
  const [busy, setBusy] = useState(false)
  const signOut = async () => {
    setBusy(true)
    try { await logout() } finally { setBusy(false); onClose?.() }
  }
  return <>
    {open && <button className="mobile-scrim" aria-label="Close navigation" onClick={onClose} />}
    <aside className={`sidebar ${open ? 'sidebar-open' : ''}`}>
      <div className="brand"><span className="brand-mark"><ShieldCheck size={20} /></span><span><strong>FaceTrack</strong><small>Attendance Suite</small></span><button className="mobile-nav-close icon-button" onClick={onClose} aria-label="Close menu"><ChevronLeft size={18} /></button></div>
      <div className="nav-label">WORKSPACE</div>
      <nav className="side-nav" aria-label="Main navigation">
        {links.filter((link) => (!link.admin || user?.role === 'admin') && (!link.roles || link.roles.includes(user?.role))).map(({ label, to, icon: Icon }) => <NavLink key={to} to={to} end={to === '/'} onClick={onClose} className={({ isActive }) => `nav-link ${isActive ? 'nav-link-active' : ''}`}><Icon size={18} strokeWidth={1.8} /><span>{label}</span></NavLink>)}
      </nav>
      <div className="sidebar-bottom"><div className="sidebar-account"><span className="avatar">{user?.full_name?.[0]?.toUpperCase() || 'U'}</span><span className="account-copy"><strong>{user?.full_name}</strong><small>{user?.role}</small></span></div><button className="nav-link logout-link" onClick={signOut} disabled={busy}><LogOut size={18} /><span>{busy ? 'Signing out…' : 'Log out'}</span></button></div>
    </aside>
  </>
}
