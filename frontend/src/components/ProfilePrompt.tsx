import { useState } from "react";
import { Alert, Button, Group, Modal, Stack, Text, TextInput } from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { apiFetch } from "../api/client";
import { useAuth } from "../hooks/useAuth";
import { useIsMobile } from "../hooks/useIsMobile";
import { describeError } from "../utils/errors";

/** "Später" holds for this browser session; login() in useAuth removes it. */
const DISMISSED_KEY = "profilePromptDismissed";

function wasDismissed(): boolean {
  try {
    return sessionStorage.getItem(DISMISSED_KEY) === "1";
  } catch {
    return false;
  }
}

/**
 * Asks an account without first or last name for them. Never blocks: "Später"
 * closes it until the next login. Guests are never asked.
 */
export function ProfilePrompt() {
  const { t } = useTranslation();
  const { user, refreshUser } = useAuth();
  const isMobile = useIsMobile();
  const [dismissed, setDismissed] = useState(wasDismissed);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const opened = !!user && !user.is_guest && !user.profile_complete && !dismissed;

  const later = () => {
    if (saving) return;
    try {
      sessionStorage.setItem(DISMISSED_KEY, "1");
    } catch {
      // Without storage it closes for this page view only.
    }
    setDismissed(true);
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await apiFetch("/auth/profile", {
        method: "PUT",
        body: JSON.stringify({ first_name: firstName.trim(), last_name: lastName.trim() }),
      });
      await refreshUser();
    } catch (err) {
      setError(describeError(err, t));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal opened={opened} onClose={later} title={t("profile.title")} fullScreen={isMobile} centered>
      <form onSubmit={save}>
        <Stack>
          <Text size="sm" c="dimmed">{t("profile.intro")}</Text>
          {error && <Alert color="red" icon={<IconAlertCircle size={16} />}>{error}</Alert>}
          <TextInput label={t("profile.firstName")} required maxLength={100} autoComplete="given-name"
            value={firstName} onChange={(e) => setFirstName(e.target.value)} />
          <TextInput label={t("profile.lastName")} required maxLength={100} autoComplete="family-name"
            value={lastName} onChange={(e) => setLastName(e.target.value)} />
          <Group justify="flex-end" wrap="wrap">
            <Button variant="default" onClick={later} disabled={saving}>{t("profile.later")}</Button>
            <Button type="submit" loading={saving}>{t("common.save")}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}
