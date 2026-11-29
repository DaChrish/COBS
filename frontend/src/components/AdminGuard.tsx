import { Navigate } from "react-router-dom";
import { Center, Loader } from "@mantine/core";
import { meets, useAuth, type AdminNeed } from "../hooks/useAuth";
import { ConnectionFailed } from "./AuthGuard";

/**
 * A management page. Without login → /login; logged in without the stage
 * `need` → the start page (the login page would only confuse).
 */
export function AdminGuard({ children, need = "staff" }: { children: React.ReactNode; need?: AdminNeed }) {
  const { user, loading, connectionError, retry } = useAuth();
  if (loading) return <Center h="50vh"><Loader /></Center>;
  if (!user && connectionError) return <ConnectionFailed onRetry={retry} />;
  if (!user) return <Navigate to="/login" replace />;
  if (!meets(user, need)) return <Navigate to="/" replace />;
  return <>{children}</>;
}
