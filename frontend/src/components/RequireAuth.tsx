import { Navigate, Outlet, useLocation } from "react-router-dom";
import { getCurrentUser } from "@/lib/auth";

const RequireAuth = () => {
  const location = useLocation();
  const user = getCurrentUser();

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return <Outlet />;
};

export default RequireAuth;
