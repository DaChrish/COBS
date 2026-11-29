import { useState } from "react";
import { Link } from "react-router-dom";
import { Container, Title, Paper, PasswordInput, Button, Stack, Alert, Group, Image, Text } from "@mantine/core";
import { IconCheck, IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { apiFetch } from "../api/client";
import type { Cube } from "../api/types";
import { useApi } from "../hooks/useApi";
import { useAuth } from "../hooks/useAuth";
import { describeError } from "../utils/errors";

const MIN_PASSWORD_LENGTH = 8;

export function AccountPage() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { data: myCubes } = useApi<Cube[]>(user ? `/cubes?owner_id=${user.id}` : null);
  const [currentPassword, setCurrentPassword] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError] = useState("");
  // An impersonating admin changes the password without knowing the old one.
  const isImpersonating = !!localStorage.getItem("admin_token");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (password.length < MIN_PASSWORD_LENGTH) { setError(t("account.passwordTooShort")); return; }
    if (password !== confirm) { setError(t("account.passwordMismatch")); return; }
    setLoading(true);
    setError("");
    setSuccess(false);
    try {
      await apiFetch("/auth/change-password", {
        method: "POST",
        body: JSON.stringify(
          isImpersonating
            ? { new_password: password }
            : { current_password: currentPassword, new_password: password }
        ),
      });
      setSuccess(true);
      setCurrentPassword("");
      setPassword("");
      setConfirm("");
    } catch (err) {
      setError(describeError(err, t));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Container size="xs">
      <Title order={3} mb="md">{t("account.title")}</Title>
      <Paper withBorder p="xl" radius="md">
        <form onSubmit={handleSubmit}>
          <Stack>
            {success && <Alert color="green" icon={<IconCheck size={16} />}>{t("account.passwordChanged")}</Alert>}
            {error && <Alert color="red" icon={<IconAlertCircle size={16} />}>{error}</Alert>}
            {!isImpersonating && (
              <PasswordInput label={t("account.currentPassword")} required value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)} />
            )}
            <PasswordInput label={t("account.newPassword")} description={t("account.passwordHint")} required
              minLength={MIN_PASSWORD_LENGTH} value={password} onChange={(e) => setPassword(e.target.value)} />
            <PasswordInput label={t("account.confirm")} required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
            <Button type="submit" loading={loading}>{t("account.changePassword")}</Button>
          </Stack>
        </form>
      </Paper>
      {myCubes && myCubes.length > 0 && (
        <>
          <Title order={4} mt="xl" mb="sm">{t("account.myCubes")}</Title>
          <Stack gap="xs">
            {myCubes.map((cube) => (
              <Paper key={cube.id} withBorder p="sm" radius="md" component={Link} to={`/cubes/${cube.id}`}
                style={{ textDecoration: "none", color: "inherit" }}>
                <Group gap="sm" wrap="nowrap">
                  {cube.image_url && (
                    <Image src={cube.image_url} alt="" w={40} h={40} radius="sm" fit="cover" style={{ flexShrink: 0 }} />
                  )}
                  <Text fw={500} style={{ overflowWrap: "anywhere", minWidth: 0 }}>{cube.name}</Text>
                </Group>
              </Paper>
            ))}
          </Stack>
        </>
      )}
    </Container>
  );
}
