import api from './api'

export const listClassrooms = (params = {}) => api.get('/classrooms', { params }).then((r) => r.data)
export const getClassroom = (id) => api.get(`/classrooms/${id}`).then((r) => r.data)
export const createClassroom = (payload) => api.post('/classrooms', payload).then((r) => r.data)
export const updateClassroom = (id, payload) => api.put(`/classrooms/${id}`, payload).then((r) => r.data)
export const setClassroomActive = (id, is_active) => api.patch(`/classrooms/${id}/status`, { is_active }).then((r) => r.data)
export const assignClassroomTeacher = (id, teacher_id) => api.put(`/classrooms/${id}/teacher`, { teacher_id }).then((r) => r.data)
export const listClassroomStudents = (id, params = {}) => api.get(`/classrooms/${id}/students`, { params }).then((r) => r.data)
export const listTeachers = () => api.get('/classrooms/teachers').then((r) => r.data)
