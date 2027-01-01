import { NavLink, Outlet } from 'react-router-dom'

const reportLinks = [
  { label: 'Overview', to: '/reports', end: true },
  { label: 'Daily', to: '/reports/daily' },
  { label: 'Monthly', to: '/reports/monthly' },
  { label: 'Low attendance', to: '/reports/low-attendance' },
]

export default function ReportsLayout() {
  return <>
    <nav className="reports-subnav" aria-label="Report navigation">
      {reportLinks.map(({ label, to, end }) => <NavLink key={to} to={to} end={end}>{label}</NavLink>)}
    </nav>
    <Outlet />
  </>
}
