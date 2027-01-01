import { Navigate, Route, Routes } from 'react-router-dom'
import AppLayout from './layouts/AppLayout'
import ProtectedRoute from './components/common/ProtectedRoute'
import Login from './pages/Login'
import Dashboard from './pages/Dashboard'
import Students from './pages/Students'
import StudentDetails from './pages/StudentDetails'
import StudentForm from './pages/StudentForm'
import NotFound from './pages/NotFound'
import Placeholder from './pages/Placeholder'
import Classrooms from './pages/Classrooms'
import ClassroomDetails from './pages/ClassroomDetails'
import AddClassroom from './pages/AddClassroom'
import EditClassroom from './pages/EditClassroom'
import FaceEnrollment from './pages/FaceEnrollment'
import AttendanceSessions from './pages/AttendanceSessions'
import CreateAttendanceSession from './pages/CreateAttendanceSession'
import AttendanceSessionDetails from './pages/AttendanceSessionDetails'
import Loading from './components/common/Loading'
import LiveAttendance from './pages/LiveAttendance'
import ManualAttendance from './pages/ManualAttendance'
import AttendanceDetails from './pages/AttendanceDetails'
import Reports from './pages/Reports'
import DailyReport from './pages/DailyReport'
import MonthlyReport from './pages/MonthlyReport'
import StudentAttendanceReport from './pages/StudentAttendanceReport'
import ClassroomReport from './pages/ClassroomReport'
import ReportsLayout from './components/layout/ReportsLayout'
import LowAttendanceReport from './pages/LowAttendanceReport'
import { useAuth } from './context/AuthContext'
import './App.css'

function LoginRoute() {
  const { user, loading } = useAuth()
  if (loading) return <Loading label="Checking your session" />
  return user ? <Navigate to="/" replace /> : <Login />
}

export default function App() {
  return <Routes>
    <Route path="/login" element={<LoginRoute />} />
    <Route element={<ProtectedRoute />}><Route element={<AppLayout />}>
      <Route index element={<Dashboard />} />
      <Route path="students" element={<Students />} />
      <Route path="students/new" element={<ProtectedRoute roles={['admin']} />}><Route index element={<StudentForm />} /></Route>
      <Route path="students/:studentId" element={<StudentDetails />} />
      <Route path="students/:studentId/face-enrollment" element={<ProtectedRoute roles={['admin', 'teacher']} />}><Route index element={<FaceEnrollment />} /></Route>
      <Route path="students/:studentId/edit" element={<ProtectedRoute roles={['admin']} />}><Route index element={<StudentForm />} /></Route>
      <Route path="classrooms" element={<Classrooms />} />
      <Route path="classrooms/new" element={<ProtectedRoute roles={['admin']} />}><Route index element={<AddClassroom />} /></Route>
      <Route path="classrooms/:classroomId" element={<ClassroomDetails />} />
      <Route path="classrooms/:classroomId/edit" element={<ProtectedRoute roles={['admin']} />}><Route index element={<EditClassroom />} /></Route>
      <Route path="attendance" element={<AttendanceSessions />} />
      <Route path="attendance/new" element={<ProtectedRoute roles={['admin', 'teacher']} />}><Route index element={<CreateAttendanceSession />} /></Route>
      <Route path="attendance/:sessionId" element={<AttendanceSessionDetails />} />
      <Route path="live-attendance" element={<ProtectedRoute roles={['admin', 'teacher']} />}><Route index element={<LiveAttendance />} /></Route>
      <Route path="manual-attendance" element={<ProtectedRoute roles={['admin', 'teacher', 'operator']} />}><Route index element={<ManualAttendance />} /></Route>
      <Route path="attendance-records/:attendanceId" element={<ProtectedRoute roles={['admin', 'teacher', 'operator']} />}><Route index element={<AttendanceDetails />} /></Route>
      <Route path="reports" element={<ReportsLayout />}>
        <Route index element={<Reports />} />
        <Route path="daily" element={<DailyReport />} />
        <Route path="monthly" element={<MonthlyReport />} />
        <Route path="student/:studentId" element={<StudentAttendanceReport />} />
        <Route path="classroom/:classroomId" element={<ClassroomReport />} />
        <Route path="low-attendance" element={<LowAttendanceReport />} />
      </Route>
      <Route path="users" element={<ProtectedRoute roles={['admin']} />}><Route index element={<Placeholder title="Users" description="Manage school accounts from the administrator tools." />} /></Route>
      <Route path="settings" element={<Placeholder title="Settings" description="System settings will be available in a later stage." />} />
    </Route></Route>
    <Route path="*" element={<NotFound />} />
  </Routes>
}
