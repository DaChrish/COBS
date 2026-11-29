import { useEffect, useState } from "react";
import { Button, Card, Group, Stack, Table, Text, Title } from "@mantine/core";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { ApiError, apiFetch } from "../../api/client";
import { useAuth } from "../../hooks/useAuth";
import type { TeamMember, UserSummary } from "../../api/types";
import { describeFailure } from "../../utils/errors";
import { notifyError } from "../../utils/notify";
import { UserPicker } from "./UserPicker";

/** The people who manage a tournament: list, remove (never the last), add via search. */
export function TournamentTeamCard({ tournamentId }: { tournamentId: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { user, refreshUser } = useAuth();
  const [team, setTeam] = useState<TeamMember[] | null>(null);
  const [picked, setPicked] = useState<UserSummary | null>(null);
  // A new key empties the picker after an add.
  const [pickerKey, setPickerKey] = useState(0);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let current = true;
    apiFetch<TeamMember[]>(`/tournaments/${tournamentId}/team`)
      .then((members) => {
        if (current) setTeam(members);
      })
      .catch((e) => {
        if (current) notifyError(describeFailure(e, t("team.loadFailed"), t));
      });
    return () => {
      current = false;
    };
  }, [tournamentId]);

  /** Every change answers with the whole team, which replaces the list. */
  const save = async (path: string, init: RequestInit) => {
    setSaving(true);
    try {
      setTeam(await apiFetch<TeamMember[]>(path, init));
      return true;
    } catch (e) {
      notifyError(describeFailure(e, t("team.saveFailed"), t));
      return false;
    } finally {
      setSaving(false);
    }
  };

  const add = async () => {
    if (!picked) return;
    const ok = await save(`/tournaments/${tournamentId}/team`, {
      method: "POST",
      body: JSON.stringify({ user_id: picked.id }),
    });
    if (ok) {
      setPicked(null);
      setPickerKey((k) => k + 1);
    }
  };

  const remove = async (userId: string) => {
    const ok = await save(`/tournaments/${tournamentId}/team/${userId}`, { method: "DELETE" });
    if (!ok || userId !== user?.id) return;
    // Removed oneself: without an area role there is no access left to this tournament.
    try {
      await apiFetch(`/tournaments/${tournamentId}/team`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) {
        // The menu and the overview follow the rights that are left.
        await refreshUser().catch(() => {});
        navigate("/admin");
      }
    }
  };

  const last = team?.length === 1;

  return (
    <Card withBorder>
      <Stack gap="sm">
        <Title order={4}>{t("team.title")}</Title>
        {team && (
          <Table>
            <Table.Tbody>
              {team.map((m) => (
                <Table.Tr key={m.user_id}>
                  <Table.Td>
                    <Text size="sm" fw={500} style={{ overflowWrap: "anywhere" }}>{m.username}</Text>
                    {(m.first_name || m.last_name) && (
                      <Text size="xs" c="dimmed" style={{ overflowWrap: "anywhere" }}>
                        {[m.first_name, m.last_name].filter(Boolean).join(" ")}
                      </Text>
                    )}
                  </Table.Td>
                  <Table.Td ta="right">
                    <Button
                      size="xs"
                      variant="subtle"
                      color="red"
                      disabled={last || saving}
                      onClick={() => remove(m.user_id)}
                    >
                      {t("team.remove")}
                    </Button>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
        {last && <Text size="sm" c="dimmed">{t("team.lastMember")}</Text>}
        <Group align="flex-end" gap="sm" wrap="wrap">
          <div style={{ flex: "1 1 200px", minWidth: 0 }}>
            <UserPicker
              key={pickerKey}
              label={t("team.pick")}
              excludeIds={team?.map((m) => m.user_id)}
              onPick={setPicked}
              disabled={saving}
            />
          </div>
          <Button onClick={add} disabled={!picked} loading={saving}>
            {t("team.add")}
          </Button>
        </Group>
      </Stack>
    </Card>
  );
}
