import { Navigate, useLocation } from "react-router-dom";
import { HOME, useAuth } from "../context/AuthContext";
import LoadingState from "../components/ui/LoadingState";

export default function ProtectedRoute({ roles, children }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <LoadingState label="Checking session…" fullscreen />;
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />;
  if (roles && !roles.includes(user.role)) return <Navigate to={HOME[user.role] || "/login"} replace />;
  return children;
}
