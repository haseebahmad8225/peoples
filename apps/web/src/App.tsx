import React from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider, useAuth } from './auth/AuthContext'
import { Layout } from './components/Layout'
import { LoginPage } from './pages/auth/LoginPage'
import { PeopleDirectoryPage } from './pages/core/PeopleDirectoryPage'
import { PersonProfilePage } from './pages/core/PersonProfilePage'
import { OrgChartPage } from './pages/core/OrgChartPage'
import { DocumentsPage } from './pages/core/DocumentsPage'
import { AuditLogPage } from './pages/core/AuditLogPage'
import { PrivacyGdprPage } from './pages/core/PrivacyGdprPage'
import { OffersPage } from './pages/onboarding/OffersPage'
import { OnboardingChecklistsPage } from './pages/onboarding/OnboardingChecklistsPage'
import { CompliancePage } from './pages/onboarding/CompliancePage'
import { PolicyQAPage } from './pages/onboarding/PolicyQAPage'
import { GoalsPage } from './pages/performance/GoalsPage'
import { FeedbackOneOnOnePage } from './pages/performance/FeedbackOneOnOnePage'
import { ReviewsPage } from './pages/performance/ReviewsPage'
import { JobBoardPage } from './pages/hiring/JobBoardPage'
import { AtsPipelinePage } from './pages/hiring/AtsPipelinePage'
import { PulseSurveysPage } from './pages/retention/PulseSurveysPage'
import { AttritionDashboardPage } from './pages/retention/AttritionDashboardPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, staleTime: 10_000 },
  },
})

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth()
  if (loading) {
    return <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">Loading PeopleOS...</div>
  }
  if (!user) return <Navigate to="/login" replace />
  return <>{children}</>
}

function RequireRoles({ roles, children }: { roles: string[]; children: React.ReactNode }) {
  const { user } = useAuth()
  if (!user || !roles.includes(user.system_role)) {
    return <Navigate to="/people" replace />
  }
  return <>{children}</>
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/"
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route index element={<Navigate to="/people" replace />} />
        <Route path="people" element={<PeopleDirectoryPage />} />
        <Route path="people/:personId" element={<PersonProfilePage />} />
        <Route
          path="org"
          element={
            <RequireRoles roles={['admin', 'hr', 'manager', 'employee']}>
              <OrgChartPage />
            </RequireRoles>
          }
        />
        <Route path="documents" element={<DocumentsPage />} />
        <Route path="hiring/jobs" element={<JobBoardPage />} />
        <Route
          path="hiring/pipeline"
          element={
            <RequireRoles roles={['admin', 'hr', 'manager', 'employee']}>
              <AtsPipelinePage />
            </RequireRoles>
          }
        />
        <Route path="offers" element={<OffersPage />} />
        <Route
          path="onboarding"
          element={
            <RequireRoles roles={['admin', 'hr', 'manager', 'employee']}>
              <OnboardingChecklistsPage />
            </RequireRoles>
          }
        />
        <Route
          path="compliance"
          element={
            <RequireRoles roles={['admin', 'hr', 'manager', 'employee']}>
              <CompliancePage />
            </RequireRoles>
          }
        />
        <Route
          path="policy-qa"
          element={
            <RequireRoles roles={['admin', 'hr', 'manager', 'employee']}>
              <PolicyQAPage />
            </RequireRoles>
          }
        />
        <Route
          path="performance/goals"
          element={
            <RequireRoles roles={['admin', 'hr', 'manager', 'employee']}>
              <GoalsPage />
            </RequireRoles>
          }
        />
        <Route
          path="performance/feedback"
          element={
            <RequireRoles roles={['admin', 'hr', 'manager', 'employee']}>
              <FeedbackOneOnOnePage />
            </RequireRoles>
          }
        />
        <Route
          path="performance/reviews"
          element={
            <RequireRoles roles={['admin', 'hr', 'manager', 'employee']}>
              <ReviewsPage />
            </RequireRoles>
          }
        />
        <Route
          path="retention/surveys"
          element={
            <RequireRoles roles={['admin', 'hr', 'manager', 'employee']}>
              <PulseSurveysPage />
            </RequireRoles>
          }
        />
        <Route
          path="retention/dashboard"
          element={
            <RequireRoles roles={['admin', 'hr', 'manager']}>
              <AttritionDashboardPage />
            </RequireRoles>
          }
        />
        <Route
          path="audit"
          element={
            <RequireRoles roles={['admin', 'hr']}>
              <AuditLogPage />
            </RequireRoles>
          }
        />
        <Route path="privacy" element={<PrivacyGdprPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/people" replace />} />
    </Routes>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  )
}
