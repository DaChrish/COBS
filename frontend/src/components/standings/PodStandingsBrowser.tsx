import { useState } from "react";
import { Alert, Badge, Card, Center, Group, Loader, SegmentedControl, Select, Stack, Text } from "@mantine/core";
import { IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import type { Draft } from "../../api/types";
import { useIsMobile } from "../../hooks/useIsMobile";
import { usePodStandings } from "../../hooks/usePodStandings";
import { PodStandingsTable } from "./PodStandingsTable";

/** Up to this many drafts the choice is a segmented control, beyond it a select. */
const MAX_SEGMENTS = 4;

/**
 * All pod tables of one draft, with a choice of the draft (the latest by
 * default). The caller keeps `drafts` live and changes `refreshKey` after
 * each reload, so a table is never asked for a draft the list no longer has.
 */
export function PodStandingsBrowser({ tournamentId, drafts, highlightPlayerId, refreshKey }: {
  tournamentId: string;
  drafts: Draft[];
  highlightPlayerId?: string;
  refreshKey: string;
}) {
  const { t } = useTranslation();
  const compact = useIsMobile();
  const [selected, setSelected] = useState<string | null>(null);

  const sorted = [...drafts].sort((a, b) => a.round_number - b.round_number);
  const latest = sorted.length > 0 ? sorted[sorted.length - 1] : undefined;
  // A draft that is gone (e.g. reset) falls back to the latest one.
  const shown = sorted.find((d) => d.id === selected) ?? latest;

  const { pods, error, loading } = usePodStandings(tournamentId, shown?.id ?? null, refreshKey);

  if (!shown) return <Text c="dimmed">{t("podStandings.noDrafts")}</Text>;

  const options = sorted.map((d) => ({ value: d.id, label: t("podStandings.draft", { n: d.round_number }) }));
  const isMine = (entries: { player_id: string }[]) =>
    highlightPlayerId !== undefined && entries.some((e) => e.player_id === highlightPlayerId);
  // The own pod first, the others by pod number.
  const ordered = [...(pods ?? [])].sort((a, b) =>
    Number(isMine(b.entries)) - Number(isMine(a.entries)) || a.pod_number - b.pod_number
  );

  return (
    <Stack gap="md">
      {options.length > MAX_SEGMENTS ? (
        <Select data={options} value={shown.id} onChange={(v) => v && setSelected(v)}
          allowDeselect={false} aria-label={t("hub.drafts")} maw={200} />
      ) : (
        <SegmentedControl data={options} value={shown.id} onChange={setSelected} />
      )}
      {/* The error belongs to `shown`, which is always one of `drafts`. */}
      {error && (
        <Alert color="red" icon={<IconAlertCircle size={20} />} title={t("podStandings.loadFailed")}>
          {error}
        </Alert>
      )}
      {loading && <Center><Loader size="sm" /></Center>}
      {ordered.map((pod) => (
        <Card key={pod.pod_id} withBorder padding={compact ? "xs" : "sm"}>
          <Group gap="xs" mb="xs">
            <Text fw={500}>{t("podStandings.pod", { n: pod.pod_number, cube: pod.cube_name })}</Text>
            {isMine(pod.entries) && <Badge size="sm" variant="light">{t("podStandings.yourPod")}</Badge>}
          </Group>
          <PodStandingsTable entries={pod.entries} highlightPlayerId={highlightPlayerId} />
        </Card>
      ))}
    </Stack>
  );
}
