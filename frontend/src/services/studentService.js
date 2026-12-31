import api from './api'

export async function getStudents(params = {}) {
  return (await api.get('/students', { params })).data
}

export async function getStudentById(studentId) {
  return (await api.get(`/students/${studentId}`)).data
}

export async function createStudent(payload) {
  return (await api.post('/students', payload)).data
}

export async function updateStudent(studentId, payload) {
  return (await api.put(`/students/${studentId}`, payload)).data
}

export async function updateStudentStatus(studentId, value) {
  return (await api.patch(`/students/${studentId}/status`, { status: value })).data
}

export async function uploadStudentPhoto(studentId, file) {
  const body = new FormData()
  body.append('file', file)
  return (await api.post(`/students/${studentId}/photo`, body)).data
}

export async function searchStudents(query, params = {}) {
  return (await api.get('/students/search', { params: { q: query, ...params } })).data
}

export async function getClassroomChoices() {
  return (await api.get('/classrooms/choices')).data
}

export async function getStudentPhoto(studentId) {
  return (await api.get(`/students/${studentId}/photo`, { responseType: 'blob' })).data
}
