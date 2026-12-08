import api from "./api";

const get = (path) => (department) => api.get(`/analytics/${path}/`, { params: department ? { department } : {} }).then((r) => r.data);

export const analyticsService = {
  overview: get("overview"),
  departments: get("departments"),
  branches: get("branches"),
  packages: get("package-distribution"),
  cgpaVsPlacement: get("cgpa-vs-placement"),
  attendanceVsCgpa: get("attendance-vs-cgpa"),
  semesterTrends: get("semester-trends"),
};
