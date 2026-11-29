import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Container, Paper, Title, TextInput, PasswordInput, Button, Text, Group, Stack, Center, Alert } from "@mantine/core";
import { IconCube, IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../hooks/useAuth";
import { describeFailure } from "../utils/errors";

export function LoginPage() {
  const { t } = useTranslation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const { login } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await login(username, password);
      navigate("/");
    } catch (err) {
      setError(describeFailure(err, t("login.loginFailed"), t));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Center h="100vh" bg="var(--mantine-color-body)">
      <Container size={420} w="100%">
        <Stack align="center" mb="xl">
          <IconCube size={48} color="var(--mantine-color-blue-6)" />
          <Title order={1}>COBS</Title>
          <Text c="dimmed" size="sm">{t("login.subtitle")}</Text>
        </Stack>
        <Paper withBorder shadow="md" p="xl" radius="md">
          <form onSubmit={handleSubmit}>
            <Stack>
              {error && <Alert color="red" icon={<IconAlertCircle size={16} />}>{error}</Alert>}
              <TextInput label={t("login.username")} required value={username} onChange={(e) => setUsername(e.target.value)}
                maxLength={50} />
              <PasswordInput label={t("login.password")} required value={password} onChange={(e) => setPassword(e.target.value)} />
              <Button type="submit" fullWidth loading={loading}>{t("login.loginButton")}</Button>
            </Stack>
          </form>
          <Group justify="center" mt="md">
            <Text size="sm" c="dimmed">
              {t("login.joinPrompt")} <Text component="a" href="/join" c="blue" inherit>{t("login.joinLink")}</Text>
            </Text>
          </Group>
          <Text size="sm" c="dimmed" ta="center" mt="sm">{t("login.guestHint")}</Text>
        </Paper>
      </Container>
    </Center>
  );
}
