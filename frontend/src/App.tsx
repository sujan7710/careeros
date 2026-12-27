import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "./components/auth/ProtectedRoute";
import { AuthProvider } from "./context/AuthContext";
import { AppLayout } from "./layouts/AppLayout";
import { AlertsPage } from "./pages/AlertsPage";
import { ApplicationsPage } from "./pages/ApplicationsPage";
import { AssistantPage } from "./pages/AssistantPage";
import { CandidateProfilePage } from "./pages/CandidateProfilePage";
import { CareerInsightsPage } from "./pages/CareerInsightsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DigestPage } from "./pages/DigestPage";
import { ExamsPage } from "./pages/ExamsPage";
import { GovernmentJobsPage } from "./pages/GovernmentJobsPage";
import { LoginPage } from "./pages/LoginPage";
import { OpportunitiesPage } from "./pages/OpportunitiesPage";
import { ResumesPage } from "./pages/ResumesPage";
import { SettingsPage } from "./pages/SettingsPage";

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            element={
              <ProtectedRoute>
                <AppLayout />
              </ProtectedRoute>
            }
          >
            <Route index element={<DashboardPage />} />
            <Route path="opportunities" element={<OpportunitiesPage />} />
            <Route path="government-jobs" element={<GovernmentJobsPage />} />
            <Route path="exams" element={<ExamsPage />} />
            <Route path="applications" element={<ApplicationsPage />} />
            <Route path="alerts" element={<AlertsPage />} />
            <Route path="digest" element={<DigestPage />} />
            <Route path="resumes" element={<ResumesPage />} />
            <Route path="assistant" element={<AssistantPage />} />
            <Route path="insights" element={<CareerInsightsPage />} />
            <Route path="profile" element={<CandidateProfilePage />} />
            <Route path="settings" element={<SettingsPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
