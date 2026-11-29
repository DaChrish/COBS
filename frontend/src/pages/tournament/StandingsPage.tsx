import { useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { Alert, Button, Container, Group, Title, Table, Badge, Text, Center, Loader, ScrollArea, SegmentedControl, Tooltip } from "@mantine/core";
import { IconAlertCircle, IconArrowLeft } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { STANDINGS_EVENTS } from "../../hooks/usePodStandings";
import { usePodRefresh } from "../../hooks/usePodRefresh";
import { useWebSocket } from "../../hooks/useWebSocket";
import { PodStandingsBrowser } from "../../components/standings/PodStandingsBrowser";
import type { StandingsEntry, TournamentDetail } from "../../api/types";

export function StandingsPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { t } = useTranslation();
  const { data: standings, loading, error: standingsError, refetch: refetchStandings } = useApi<StandingsEntry[]>(`/tournaments/${id}/standings`);
  const { data: tournament } = useApi<TournamentDetail>(`/tournaments/${id}`);
  const [mode, setMode] = useState<string>("tournament");
  // The drafts load only once the pod view was chosen.
  const [podsChosen, setPodsChosen] = useState(false);
  const { drafts, error: draftsError, refreshKey: podRefreshKey, reload: reloadPods } = usePodRefresh(id, podsChosen);

  // Both tables live. The pod tables wait for the fresh drafts, so they never
  // ask for a draft that is gone (e.g. reset) and show no 404 for it.
  useWebSocket(id, (event) => {
    if (!STANDINGS_EVENTS.includes(event.event)) return;
    void refetchStandings();
    void reloadPods();
  });

  if (loading) return <Center h="50vh"><Loader /></Center>;

  const myPlayer = tournament?.players.find((p) => p.user_id === user?.id);

  return (
    <Container size="md">
      <Group justify="space-between" mb="md" align="center">
        <Title order={3}>{t("standings.title")}</Title>
        <Button variant="light" size="sm" leftSection={<IconArrowLeft size={16} />}
          onClick={() => navigate(`/tournament/${id}`)}>
          {t("common.back")}
        </Button>
      </Group>
      <SegmentedControl mb="md" value={mode} onChange={(value) => {
        setMode(value);
        if (value === "pods") setPodsChosen(true);
      }} data={[
        { value: "tournament", label: t("standings.modeTournament") },
        { value: "pods", label: t("standings.modePods") },
      ]} />
      {mode === "pods" && (
        <>
          {draftsError && (
            <Alert color="red" icon={<IconAlertCircle size={20} />} mb="md" title={t("podStandings.draftsLoadFailed")}>
              {draftsError}
            </Alert>
          )}
          {drafts && id ? (
            <PodStandingsBrowser tournamentId={id} drafts={drafts} highlightPlayerId={myPlayer?.id}
              refreshKey={podRefreshKey} />
          ) : !draftsError && <Center><Loader size="sm" /></Center>}
        </>
      )}
      {mode === "tournament" && standingsError && (
        // A failed reload keeps the last table below.
        <Alert color="red" icon={<IconAlertCircle size={20} />} mb="md" title={t("standings.loadFailed")}>
          {standingsError}
        </Alert>
      )}
      {mode === "tournament" && (
        <ScrollArea>
          <Table striped highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>#</Table.Th>
                <Table.Th>{t("standings.player")}</Table.Th>
                <Table.Th ta="right">{t("standings.points")}</Table.Th>
                <Table.Th ta="right">W-L-D</Table.Th>
                <Table.Th ta="right">
                  <Tooltip events={{ hover: true, touch: true, focus: true }} label={t("standings.omwTooltip")} withArrow>
                    <Text span size="sm" style={{ cursor: "help", textDecoration: "underline dotted" }}>OMW%</Text>
                  </Tooltip>
                </Table.Th>
                <Table.Th ta="right">
                  <Tooltip events={{ hover: true, touch: true, focus: true }} label={t("standings.gwTooltip")} withArrow>
                    <Text span size="sm" style={{ cursor: "help", textDecoration: "underline dotted" }}>GW%</Text>
                  </Tooltip>
                </Table.Th>
                <Table.Th ta="right">
                  <Tooltip events={{ hover: true, touch: true, focus: true }} label={t("standings.ogwTooltip")} withArrow>
                    <Text span size="sm" style={{ cursor: "help", textDecoration: "underline dotted" }}>OGW%</Text>
                  </Tooltip>
                </Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {standings?.map((s, i) => (
                <Table.Tr key={s.player_id}
                  style={s.player_id === myPlayer?.id ? { background: "var(--mantine-color-blue-light)" } : undefined}>
                  <Table.Td>{i + 1}</Table.Td>
                  <Table.Td>
                    {s.username}
                    {s.dropped && <Badge color="red" size="xs" ml="xs">Dropped</Badge>}
                  </Table.Td>
                  <Table.Td ta="right" fw={600}>{s.match_points}</Table.Td>
                  <Table.Td ta="right">{s.match_wins}-{s.match_losses}-{s.match_draws}</Table.Td>
                  <Table.Td ta="right">{(s.omw_percent * 100).toFixed(1)}%</Table.Td>
                  <Table.Td ta="right">{(s.gw_percent * 100).toFixed(1)}%</Table.Td>
                  <Table.Td ta="right">{(s.ogw_percent * 100).toFixed(1)}%</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </ScrollArea>
      )}
    </Container>
  );
}
