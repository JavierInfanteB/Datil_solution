import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import AppLayout from "./layouts/AppLayout";
import { NAV_ITEMS, homeFor } from "./lib/roles";
import AdminSettings from "./pages/AdminSettings";
import AdvisorDashboard from "./pages/AdvisorDashboard";
import AuditorConsole from "./pages/AuditorConsole";
import ClientPortal from "./pages/ClientPortal";
import LoginPage from "./pages/LoginPage";
import NotFound from "./pages/NotFound";
import OperationsConsole from "./pages/OperationsConsole";
import PortfolioManagerView from "./pages/PortfolioManagerView";
import RiskComplianceDesk from "./pages/RiskComplianceDesk";
import { useAuthStore, type UserRole } from "./store/auth";

/** Client-side route guard. The API enforces the same roles; this only shapes the navigation. */
function RequireRole({ roles, children }: { roles?: UserRole[]; children: ReactNode }) {
  const user = useAuthStore((s) => s.user);
  const location = useLocation();
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (roles && !roles.includes(user.role)) return <Navigate to={homeFor(user.role)} replace />;
  return <>{children}</>;
}

function HomeRedirect() {
  const user = useAuthStore((s) => s.user);
  return <Navigate to={user ? homeFor(user.role) : "/login"} replace />;
}

const PAGES: Record<string, ReactNode> = {
  "/client": <ClientPortal />,
  "/advisor": <AdvisorDashboard />,
  "/operations": <OperationsConsole />,
  "/risk": <RiskComplianceDesk />,
  "/portfolio-manager": <PortfolioManagerView />,
  "/audit": <AuditorConsole />,
  "/admin": <AdminSettings />,
};

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireRole>
            <AppLayout />
          </RequireRole>
        }
      >
        <Route index element={<HomeRedirect />} />
        {NAV_ITEMS.map((item) => (
          <Route
            key={item.to}
            path={item.to}
            element={<RequireRole roles={item.roles}>{PAGES[item.to]}</RequireRole>}
          />
        ))}
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
