import React, { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import "./index.css";

import { AuthProvider, useAuth } from "./auth/AuthContext";
import { LoginPage, RegisterPage } from "./auth/AuthPages";
import { Layout } from "./components/Layout";
import { ConfirmProvider, ErrorBoundary, Loading, ThemeProvider } from "./components/ui";
import { ToastProvider } from "./lib/toast";
import { LiveProvider } from "./lib/live";
import { installErrorReporting } from "./lib/report";

// Everything past login is loaded on demand. The shell — login, the session
// check, the app chrome — stays eager so the first paint is instant and the
// code that first paint needs is small. Then an admin pulls only the admin
// pages and a candidate only theirs, over a role boundary they never cross: a
// candidate sitting an exam never ships the whole console down a hall's wifi,
// and the heavy editor and terminal (already their own chunks) arrive only when
// a lab question is opened. `named` keeps the one-liners honest — these modules
// export by name, and lazy() wants a default.
const named = <T,>(load: () => Promise<Record<string, unknown>>, key: string) =>
  lazy(() => load().then((m) => ({ default: m[key] as React.ComponentType<T> })));

const AdminDashboard = named(() => import("./admin/Results"), "AdminDashboard");
const AuditLog = named(() => import("./admin/Results"), "AuditLog");
const Results = named(() => import("./admin/Results"), "Results");
const MailSettings = named(() => import("./admin/MailSettings"), "MailSettings");
const ExamBuilder = named(() => import("./admin/Exams"), "ExamBuilder");
const ExamList = named(() => import("./admin/Exams"), "ExamList");
const ExamWizard = named(() => import("./admin/ExamWizard"), "ExamWizard");
const ExamPreview = named(() => import("./admin/ExamPreview"), "ExamPreview");
const Monitor = named(() => import("./admin/Monitor"), "Monitor");
const QuestionBank = named(() => import("./admin/QuestionBank"), "QuestionBank");
const QuestionAnalytics = named(() => import("./admin/QuestionAnalytics"), "QuestionAnalytics");
const QuestionPage = named(() => import("./admin/QuestionPage"), "QuestionPage");
const FormBuilder = named(() => import("./admin/Forms"), "FormBuilder");
const FormList = named(() => import("./admin/Forms"), "FormList");
const CandidateDetail = named(() => import("./admin/CandidateDetail"), "CandidateDetail");
const AttemptReview = named(() => import("./admin/Review"), "AttemptReview");
const ReviewQueue = named(() => import("./admin/ReviewQueue"), "ReviewQueue");
const CandidateHome = named(() => import("./candidate/CandidatePages"), "CandidateHome");
const CandidateResult = named(() => import("./candidate/CandidatePages"), "CandidateResult");
const Instructions = named(() => import("./candidate/Instructions"), "Instructions");
const ExamRunner = named(() => import("./candidate/ExamRunner"), "ExamRunner");

function Guard({ role, children }: { role?: "admin" | "candidate"; children: React.ReactNode }) {
  const { user, ready } = useAuth();
  const loc = useLocation();
  if (!ready) return <Loading label="Checking your session" />;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  // The server enforces this too; this only avoids showing a page that would 403.
  if (role && user.role !== role) {
    return <Navigate to={user.role === "admin" ? "/admin" : "/exams"} replace />;
  }
  return <>{children}</>;
}

function Home() {
  const { user, ready } = useAuth();
  if (!ready) return <Loading />;
  if (!user) return <Navigate to="/login" replace />;
  return <Navigate to={user.role === "admin" ? "/admin" : "/exams"} replace />;
}

function App() {
  return (
    <Suspense fallback={<Loading label="Loading" />}>
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      {/* The exam runner is full-screen: no app chrome to distract or click away. */}
      <Route path="/attempts/:attemptId"
             element={<Guard role="candidate"><ErrorBoundary fullscreen><ExamRunner /></ErrorBoundary></Guard>} />

      {/* The paper preview takes the window for the same reason, and sits
          outside the console for a second one: a console merely covered is
          still read by a screen reader and still walked by the tab key. */}
      <Route path="/admin/exams/:examId/preview"
             element={<Guard role="admin"><ErrorBoundary fullscreen><ExamPreview /></ErrorBoundary></Guard>} />

      <Route element={<Guard><Layout /></Guard>}>
        <Route path="/exams" element={<Guard role="candidate"><CandidateHome /></Guard>} />
        <Route path="/exams/:examId/instructions"
               element={<Guard role="candidate"><Instructions /></Guard>} />
        <Route path="/attempts/:attemptId/result"
               element={<Guard role="candidate"><CandidateResult /></Guard>} />

        <Route path="/admin" element={<Guard role="admin"><AdminDashboard /></Guard>} />
        <Route path="/admin/exams" element={<Guard role="admin"><ExamList /></Guard>} />
        <Route path="/admin/exams/new" element={<Guard role="admin"><ExamWizard /></Guard>} />
        <Route path="/admin/exams/:examId/setup"
               element={<Guard role="admin"><ExamWizard /></Guard>} />
        <Route path="/admin/exams/:examId" element={<Guard role="admin"><ExamBuilder /></Guard>} />
        <Route path="/admin/exams/:examId/candidates/:userId"
               element={<Guard role="admin"><CandidateDetail /></Guard>} />
        <Route path="/admin/exams/:examId/monitor" element={<Guard role="admin"><Monitor /></Guard>} />
        <Route path="/admin/exams/:examId/results" element={<Guard role="admin"><Results /></Guard>} />
        <Route path="/admin/exams/:examId/review" element={<Guard role="admin"><ReviewQueue /></Guard>} />
        <Route path="/admin/attempts/:attemptId" element={<Guard role="admin"><AttemptReview /></Guard>} />
        <Route path="/admin/forms" element={<Guard role="admin"><FormList /></Guard>} />
        <Route path="/admin/forms/new" element={<Guard role="admin"><FormBuilder /></Guard>} />
        <Route path="/admin/forms/:formId" element={<Guard role="admin"><FormBuilder /></Guard>} />
        <Route path="/admin/questions" element={<Guard role="admin"><QuestionBank /></Guard>} />
        <Route path="/admin/questions/analytics"
               element={<Guard role="admin"><QuestionAnalytics /></Guard>} />
        <Route path="/admin/questions/new" element={<Guard role="admin"><QuestionPage /></Guard>} />
        <Route path="/admin/questions/:questionId"
               element={<Guard role="admin"><QuestionPage /></Guard>} />
        <Route path="/admin/settings/mail" element={<Guard role="admin"><MailSettings /></Guard>} />
        <Route path="/admin/audit" element={<Guard role="admin"><AuditLog /></Guard>} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    </Suspense>
  );
}

installErrorReporting();

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <ThemeProvider>
        <ToastProvider>
          <ConfirmProvider>
            <LiveProvider>
              <AuthProvider><ErrorBoundary fullscreen><App /></ErrorBoundary></AuthProvider>
            </LiveProvider>
          </ConfirmProvider>
        </ToastProvider>
      </ThemeProvider>
    </BrowserRouter>
  </React.StrictMode>
);
