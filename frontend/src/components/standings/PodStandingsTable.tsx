import { Badge, Group, Table, Text, Tooltip } from "@mantine/core";
import { useTranslation } from "react-i18next";
import type { PodStandingsEntry } from "../../api/types";
import { useIsMobile } from "../../hooks/useIsMobile";

/** Wide: one decimal with a percent sign; on a phone: a whole number only. */
export function formatPercent(value: number, compact: boolean): string {
  return compact ? String(Math.round(value * 100)) : (value * 100).toFixed(1) + "%";
}

function hasMatch(e: PodStandingsEntry): boolean {
  return e.match_wins + e.match_losses + e.match_draws > 0;
}

/**
 * The table of one pod. Players without a match show a dash instead of the
 * 33 % the server reports, so they do not look like players with bad results.
 */
export function PodStandingsTable({ entries, highlightPlayerId }: {
  entries: PodStandingsEntry[];
  highlightPlayerId?: string;
}) {
  const { t } = useTranslation();
  const compact = useIsMobile();
  const suffix = compact ? "" : "%";
  const noResults = entries.length > 0 && !entries.some(hasMatch);

  // A header that wraps makes its column wider than the narrow card.
  const head = { whiteSpace: "nowrap" } as const;

  const percentHeader = (label: string, tooltip: string) => (
    <Table.Th ta="right" style={head}>
      <Tooltip events={{ hover: true, touch: true, focus: true }} label={tooltip} withArrow>
        <Text span size={compact ? "xs" : "sm"} style={{ cursor: "help", textDecoration: "underline dotted" }}>
          {label}{suffix}
        </Text>
      </Tooltip>
    </Table.Th>
  );

  return (
    <>
      {noResults && <Text size="sm" c="dimmed" mb="xs">{t("podStandings.noResults")}</Text>}
      <Table striped highlightOnHover fz={compact ? "xs" : undefined} horizontalSpacing={compact ? 4 : undefined}>
        <Table.Thead>
          <Table.Tr>
            <Table.Th style={head}>#</Table.Th>
            <Table.Th style={head}>{t("standings.player")}</Table.Th>
            <Table.Th ta="right" style={head}>{t("podStandings.points")}</Table.Th>
            <Table.Th ta="right" style={head}>{t("podStandings.record")}</Table.Th>
            {percentHeader("OMW", t("standings.omwTooltip"))}
            {percentHeader("GW", t("standings.gwTooltip"))}
            {percentHeader("OGW", t("standings.ogwTooltip"))}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {entries.map((s) => {
            const percent = (value: number) => (hasMatch(s) ? formatPercent(value, compact) : "–");
            const style = {
              ...(s.player_id === highlightPlayerId ? { background: "var(--mantine-color-blue-light)" } : {}),
              ...(s.dropped ? { opacity: 0.6 } : {}),
            };
            return (
              <Table.Tr key={s.player_id} style={Object.keys(style).length > 0 ? style : undefined}>
                <Table.Td>{s.rank}</Table.Td>
                <Table.Td>
                  <Group gap={4} wrap={compact ? "wrap" : "nowrap"}>
                    <Text span inherit truncate maw={compact ? 90 : undefined}>{s.username}</Text>
                    {s.dropped && <Badge color="red" size="xs">{t("podStandings.dropped")}</Badge>}
                  </Group>
                </Table.Td>
                <Table.Td ta="right" fw={600}>{s.match_points}</Table.Td>
                <Table.Td ta="right">{s.match_wins}-{s.match_losses}-{s.match_draws}</Table.Td>
                <Table.Td ta="right">{percent(s.omw_percent)}</Table.Td>
                <Table.Td ta="right">{percent(s.gw_percent)}</Table.Td>
                <Table.Td ta="right">{percent(s.ogw_percent)}</Table.Td>
              </Table.Tr>
            );
          })}
        </Table.Tbody>
      </Table>
    </>
  );
}
