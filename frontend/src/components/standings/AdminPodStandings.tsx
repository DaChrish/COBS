import { useState } from "react";
import { Alert, Box, Button, Center, Collapse, Loader } from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import type { Match } from "../../api/types";
import { standingsRefreshKey, usePodStandings } from "../../hooks/usePodStandings";
import { PodStandingsTable } from "./PodStandingsTable";

/**
 * The table of one pod in the admin drafts tab, folded away by default. It
 * loads only while open and follows the matches and drops the admin page
 * already reloads, so it needs no connection of its own.
 */
export function AdminPodStandings({ tournamentId, draftId, podId, podMatches, players }: {
  tournamentId: string;
  draftId: string;
  podId: string;
  podMatches: Match[];
  players: { id: string; dropped: boolean }[];
}) {
  const { t } = useTranslation();
  const [opened, setOpened] = useState(false);
  const { pods, error, loading } = usePodStandings(
    tournamentId,
    opened ? draftId : null,
    opened ? standingsRefreshKey(podMatches, players) : undefined,
  );
  const podTable = pods?.find((p) => p.pod_id === podId);

  return (
    <Box mt="sm">
      <Button variant="subtle" size="xs" onClick={() => setOpened((o) => !o)}>
        {t(opened ? "podStandings.hide" : "podStandings.show")}
      </Button>
      <Collapse in={opened}>
        <Box mt="xs">
          {error && (
            <Alert color="red" icon={<IconAlertCircle size={20} />} mb="xs" title={t("podStandings.loadFailed")}>
              {error}
            </Alert>
          )}
          {loading && <Center><Loader size="sm" /></Center>}
          {podTable && <PodStandingsTable entries={podTable.entries} />}
        </Box>
      </Collapse>
    </Box>
  );
}
