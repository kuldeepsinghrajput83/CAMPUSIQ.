import { Navigate, Route, Routes } from "react-router-dom";
import { HOME, useAuth } from "./context/AuthContext";
import ProtectedRoute from "./routes/ProtectedRoute";
import Login from "./pages/Login";
import StudentLayout from "./layouts/StudentLayout";
import FacultyLayout from "./layouts/FacultyLayout";
import AdminLayout from "./layouts/AdminLayout";
import StudentDashboard from "./pages/student/StudentDashboard";
import FacultyDashboard from "./pages/faculty/FacultyDashboard";
import AdminDashboard from "./pages/admin/AdminDashboard";
import GrowthProfile from "./pages/student/GrowthProfile";
import PlacementPortal from "./pages/student/PlacementPortal";
import PlacementManagement from "./pages/staff/PlacementManagement";
import AnalyticsDashboard from "./pages/staff/AnalyticsDashboard";
import LoadingState from "./components/ui/LoadingState";

function Home() {
  const { user, loading } = useAuth();
  if (loading) return <LoadingState fullscreen />;
  return <Navigate to={user ? HOME[user.role] : "/login"} replace />;
}

const guard = (role, el) => <ProtectedRoute roles={[role]}>{el}</ProtectedRoute>;

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/student" element={guard("STUDENT", <StudentLayout />)}><Route index element={<StudentDashboard />} /><Route path="growth" element={<GrowthProfile />} /><Route path="placements" element={<PlacementPortal />} /></Route>
      <Route path="/faculty" element={guard("FACULTY", <FacultyLayout />)}><Route index element={<FacultyDashboard />} /><Route path="placements" element={<PlacementManagement />} /><Route path="analytics" element={<AnalyticsDashboard />} /></Route>
      <Route path="/admin" element={guard("ADMIN", <AdminLayout />)}><Route index element={<AdminDashboard />} /><Route path="placements" element={<PlacementManagement />} /><Route path="analytics" element={<AnalyticsDashboard />} /></Route>
      <Route path="*" element={<Home />} />
    </Routes>
  );
}
