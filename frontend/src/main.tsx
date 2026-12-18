import { StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "@fontsource/atkinson-hyperlegible-next/400.css";
import "@fontsource/atkinson-hyperlegible-next/500.css";
import "@fontsource/atkinson-hyperlegible-next/700.css";
import "./index.css";
import { CoordinatorShell, ParentShell, RoleHome, TeacherShell } from "./components/Shell";
import { ToastProvider } from "./components/ui";
import { DayProvider, SessionProvider, useSession } from "./lib/session";
import { SignIn } from "./screens/SignIn";
import { ParentChildren, ParentIndex, ParentMissed, ParentPhone, ParentToday } from "./screens/parent/Parent";
import { TeacherIndex, TeacherLessons, TeacherWindow } from "./screens/teacher/Teacher";
import { Compare, Published, Responses } from "./screens/coordinator/Coordinator";

function RequireSession({ children }: { children: ReactNode }) {
  const s = useSession();
  if (!s) return <Navigate to="/sign-in" replace />;
  return <DayProvider>{children}</DayProvider>;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <SessionProvider>
      <BrowserRouter>
        <ToastProvider>
          <Routes>
            <Route path="/sign-in" element={<SignIn />} />
            <Route path="/" element={<RequireSession><RoleHome /></RequireSession>} />
            <Route path="/parent" element={<RequireSession><ParentShell /></RequireSession>}>
              <Route index element={<ParentIndex />} />
              <Route path="children" element={<ParentChildren />} />
              <Route path="phone" element={<ParentPhone />} />
              <Route path="today" element={<ParentToday />} />
              <Route path="missed" element={<ParentMissed />} />
            </Route>
            <Route path="/teacher" element={<RequireSession><TeacherShell /></RequireSession>}>
              <Route index element={<TeacherIndex />} />
              <Route path="window" element={<TeacherWindow />} />
              <Route path="lessons" element={<TeacherLessons />} />
            </Route>
            <Route path="/coordinator" element={<RequireSession><CoordinatorShell /></RequireSession>}>
              <Route index element={<Navigate to="responses" replace />} />
              <Route path="responses" element={<Responses />} />
              <Route path="compare" element={<Compare />} />
              <Route path="published" element={<Published />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </ToastProvider>
      </BrowserRouter>
    </SessionProvider>
  </StrictMode>,
);
