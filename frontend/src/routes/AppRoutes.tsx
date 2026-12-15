import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { ProtectedRoute } from '../features/auth/ProtectedRoute';
import { LoginPage } from '../features/auth/LoginPage';
import { RegisterPage } from '../features/auth/RegisterPage';
import { ResetPasswordPage } from '../features/auth/ResetPasswordPage';
import { ForgotPasswordPage } from '../features/auth/ForgotPasswordPage';
import { VerifyEmailPage } from '../features/auth/VerifyEmailPage';
import { DevMailboxPage } from '../features/auth/DevMailboxPage';
import { SHOW_DEV_MAILBOX } from '../api/env';
import { AppShell } from '../components/layout/AppShell';
import { AnalyticsPage } from '../features/analytics/AnalyticsPage';
import { UsersPage } from '../features/users/UsersPage';
import { AppointmentsPage } from '../features/appointments/AppointmentsPage';
import { ClinicalEmrPage } from '../features/clinical/ClinicalEmrPage';
import { RehabPlansPage } from '../features/clinical/RehabPlansPage';
import { ImagingWorkspacePage } from '../features/imaging/ImagingWorkspacePage';
import { PatientChartPage } from '../features/patients/PatientChartPage';
import { PatientsPage } from '../features/patients/PatientsPage';
import { ProfilePage } from '../features/profile/ProfilePage';
import { BillingPage } from '../features/billing/BillingPage';
import { Hl7Page } from '../features/hl7/Hl7Page';
import { RisPage } from '../features/ris/RisPage';
import { CodingPage } from '../features/coding/CodingPage';
import { MyRecordPage } from '../features/record/MyRecordPage';
import { AccessLogPage } from '../features/record/AccessLogPage';
import { OperationsPage } from '../features/operations/OperationsPage';

export const AppRoutes: React.FC = () => {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/verify-email" element={<VerifyEmailPage />} />
        {SHOW_DEV_MAILBOX && <Route path="/dev/mailbox" element={<DevMailboxPage />} />}

        <Route element={<ProtectedRoute />}>
          <Route element={<AppShell />}>
            <Route path="/dashboard" element={<AnalyticsPage />} />
            <Route path="/appointments" element={<AppointmentsPage />} />
            <Route path="/profile" element={<ProfilePage />} />

            <Route element={<ProtectedRoute allowedRoles={['admin']} />}>
              <Route path="/users" element={<UsersPage />} />
              <Route path="/access-log" element={<AccessLogPage />} />
            </Route>

            <Route element={<ProtectedRoute allowedRoles={['staff', 'patient']} />}>
              <Route path="/clinical-emr" element={<ClinicalEmrPage />} />
              <Route path="/rehab-plans" element={<RehabPlansPage />} />
              <Route path="/dicom-viewer" element={<ImagingWorkspacePage />} />
            </Route>

            <Route element={<ProtectedRoute allowedRoles={['staff']} />}>
              <Route path="/patients" element={<PatientsPage />} />
              <Route path="/patients/:patientId" element={<PatientChartPage />} />
            </Route>

            <Route element={<ProtectedRoute allowedRoles={['admin', 'staff', 'patient']} />}>
              <Route path="/billing" element={<BillingPage />} />
            </Route>

            <Route element={<ProtectedRoute allowedRoles={['admin', 'staff']} />}>
              <Route path="/hl7" element={<Hl7Page />} />
              <Route path="/coding" element={<CodingPage />} />
              <Route path="/operations" element={<OperationsPage />} />
            </Route>

            <Route element={<ProtectedRoute allowedRoles={['staff']} />}>
              <Route path="/ris" element={<RisPage />} />
            </Route>

            <Route element={<ProtectedRoute allowedRoles={['patient']} />}>
              <Route path="/my-record" element={<MyRecordPage />} />
            </Route>
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </BrowserRouter>
  );
};
