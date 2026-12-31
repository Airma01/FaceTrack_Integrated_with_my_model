import { useState } from 'react'
import { Menu, Search } from 'lucide-react'
import { Outlet } from 'react-router-dom'
import Sidebar from '../components/layout/Sidebar'
import { useAuth } from '../context/AuthContext'

const TODAY_LABEL = new Intl.DateTimeFormat(undefined, { weekday: 'short', month: 'short', day: 'numeric' }).format(new Date())

export default function AppLayout() {
  const [menuOpen, setMenuOpen] = useState(false)
  const { user } = useAuth()
  return <div className="app-shell"><Sidebar open={menuOpen} onClose={() => setMenuOpen(false)} /><div className="app-main"><header className="topbar"><button className="icon-button menu-toggle" aria-label="Open menu" onClick={() => setMenuOpen(true)}><Menu size={20} /></button><div className="topbar-search"><Search size={16} /><span>School attendance workspace</span></div><div className="topbar-meta"><span className="topbar-date">{TODAY_LABEL}</span><span className="topbar-user"><span className="avatar avatar-small">{user?.full_name?.[0]?.toUpperCase() || 'U'}</span><strong>{user?.full_name}</strong></span></div></header><main className="content"><Outlet /></main></div></div>
}
