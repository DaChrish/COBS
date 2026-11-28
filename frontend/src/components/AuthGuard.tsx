import { Navigate } from "react-router-dom";
import { Button, Center, Loader, Stack, Text } from "@mantine/core";
import { useTranslation } from "react-i18next";
import { useAuth } from "../hooks/useAuth";

/** /auth/me was unreachable: the token is kept, offer a retry instead of /login. */
export function ConnectionFailed({ onRetry }: { onRetry: () => void }) {
  const { t } = useTranslation();
  return (
    <Center h="50vh">
      <Stack align="center">
        <Text>{t("auth.connectionFailed")}</Text>
        <Button onClick={onRetry}>{t("auth.retry")}</Button>
      </Stack>
    </Center>
  );
}

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const { user, loading, connectionError, retry } = useAuth();
  if (loading) return <Center h="50vh"><Loader /></Center>;
  if (!user && connectionError) return <ConnectionFailed onRetry={retry} />;
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}
