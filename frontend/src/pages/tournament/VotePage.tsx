import { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { Alert, Badge, Collapse, Container, Title, Text, Button, Card, Group, Stack, Center, Loader, ActionIcon, Image, SegmentedControl, Paper, UnstyledButton } from "@mantine/core";
import { IconThumbUp, IconThumbDown, IconMinus, IconArrowLeft, IconArrowRight, IconChevronDown, IconChevronUp, IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { ApiError, apiFetch } from "../../api/client";
import { useApi } from "../../hooks/useApi";
import { MarkdownNotes } from "../../components/MarkdownNotes";
import type { Vote, TournamentDetail } from "../../api/types";

type VoteValue = "DESIRED" | "NEUTRAL" | "AVOID";

export function VotePage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { t } = useTranslation();
  const { data: tournament } = useApi<TournamentDetail>(`/tournaments/${id}`);
  const { data: initialVotes, loading } = useApi<Vote[]>(`/tournaments/${id}/votes`);
  const [votes, setVotes] = useState<Record<string, VoteValue>>({});
  const [viewMode, setViewMode] = useState<"card" | "list">("card");
  const [cardIndex, setCardIndex] = useState(0);
  const [saving, setSaving] = useState(false);
  /** Why the last save failed; stays until a save succeeds. */
  const [saveError, setSaveError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (initialVotes) {
      const voteMap: Record<string, VoteValue> = {};
      let allVoted = true;
      for (const v of initialVotes) {
        voteMap[v.tournament_cube_id] = v.vote;
        if (v.vote === "NEUTRAL") allVoted = false;
      }
      setVotes(voteMap);
      // If all cubes already have non-NEUTRAL votes, default to list
      if (allVoted && initialVotes.length > 0) setViewMode("list");
    }
  }, [initialVotes]);

  if (loading || !tournament || !initialVotes) return <Center h="50vh"><Loader /></Center>;

  const cubes = tournament.cubes;
  const currentCube = cubes[cardIndex];
  const readonly = tournament.status !== "VOTING";

  const setVote = (tcId: string, vote: VoteValue) => {
    if (readonly) return;
    setVotes((prev) => ({ ...prev, [tcId]: vote }));
  };

  const save = async () => {
    setSaving(true);
    try {
      await apiFetch(`/tournaments/${id}/votes`, {
        method: "PUT",
        body: JSON.stringify({
          votes: Object.entries(votes).map(([tournament_cube_id, vote]) => ({ tournament_cube_id, vote })),
        }),
      });
      setSaveError(null);
      navigate(`/tournament/${id}`);
    } catch (err) {
      // The votes stay selected, so the player can simply save again.
      setSaveError(describeSaveError(err, t("vote.saveFailed"), t("draft.noConnection")));
    } finally {
      setSaving(false);
    }
  };

  const votedCount = Object.values(votes).filter((v) => v !== "NEUTRAL").length;

  return (
    <Container size="sm">
      <Group justify="space-between" mb="md">
        <Title order={3}>{readonly ? t("vote.myVotes") : t("vote.cubeVoting")}</Title>
        <SegmentedControl size="sm" value={viewMode} onChange={(v) => setViewMode(v as "card" | "list")}
          data={[{ label: t("vote.cards"), value: "card" }, { label: t("vote.list"), value: "list" }]} />
      </Group>
      {readonly && (
        <Alert color="blue" variant="light" mb="md">
          {t("vote.votingClosed")}
        </Alert>
      )}
      {!readonly && <Text size="sm" c="dimmed" mb="md">{t("vote.voted", { count: votedCount, total: cubes.length })}</Text>}

      {viewMode === "card" && currentCube && (
        <Stack>
          <Card withBorder radius="md" padding={0}>
            {currentCube.cube_image_url && (
              <div style={{ position: "relative" }}>
                <Image src={currentCube.cube_image_url} height={200} alt={currentCube.cube_name} />
                {currentCube.cube_artist && (
                  <Text size="xs" c="white" style={{ position: "absolute", bottom: 4, right: 8, textShadow: "0 0 8px rgba(0,0,0,0.7)" }}>
                    {currentCube.cube_artist}
                  </Text>
                )}
              </div>
            )}
            {!currentCube.cube_image_url && (
              <Center h={200} bg="var(--mantine-color-dark-6)">
                <Text size="xl" c="dimmed">{t("common.noImage")}</Text>
              </Center>
            )}
            <Stack p="md" gap="xs">
              <Text fw={600} size="lg">{currentCube.cube_name}</Text>
              {currentCube.cube_description?.startsWith("http") ? (
                <Text size="sm" c="dimmed" component="a" href={currentCube.cube_description} target="_blank" style={{ textDecoration: "underline" }}>
                  {currentCube.cube_description}
                </Text>
              ) : (
                <Text size="sm" c="dimmed">{currentCube.cube_description}</Text>
              )}
              {currentCube.cube_notes && <MarkdownNotes>{currentCube.cube_notes}</MarkdownNotes>}
            </Stack>
            <Group grow p="md" pt={0}>
              <VoteButton icon={<IconThumbDown size={28} />} color="red" label={t("vote.avoid")}
                active={votes[currentCube.id] === "AVOID"} onClick={() => setVote(currentCube.id, "AVOID")} />
              <VoteButton icon={<IconMinus size={28} />} color="gray" label={t("vote.neutral")}
                active={votes[currentCube.id] === "NEUTRAL"} onClick={() => setVote(currentCube.id, "NEUTRAL")} />
              <VoteButton icon={<IconThumbUp size={28} />} color="green" label={t("vote.desired")}
                active={votes[currentCube.id] === "DESIRED"} onClick={() => setVote(currentCube.id, "DESIRED")} />
            </Group>
          </Card>
          <Group justify="space-between">
            <ActionIcon variant="subtle" size="lg" disabled={cardIndex === 0}
              onClick={() => setCardIndex((i) => i - 1)}><IconArrowLeft /></ActionIcon>
            <Text size="sm" c="dimmed">{cardIndex + 1} / {cubes.length}</Text>
            <ActionIcon variant="subtle" size="lg" disabled={cardIndex === cubes.length - 1}
              onClick={() => setCardIndex((i) => i + 1)}><IconArrowRight /></ActionIcon>
          </Group>
        </Stack>
      )}

      {viewMode === "list" && (
        <Stack gap="xs">
          {cubes.map((cube) => {
            const isExpanded = expanded[cube.id] ?? false;
            const hasNotes = !!cube.cube_notes;
            return (
              <Paper key={cube.id} withBorder p="sm" radius="md">
                <Stack gap="xs">
                  <Group justify="space-between" wrap="nowrap">
                    <Group gap="xs" wrap="nowrap" style={{ flex: 1, minWidth: 0 }}>
                      <Text fw={500}>{cube.cube_name}</Text>
                      {hasNotes && (
                        <ActionIcon
                          size="sm"
                          variant="subtle"
                          onClick={() => setExpanded((p) => ({ ...p, [cube.id]: !isExpanded }))}
                          aria-label={isExpanded ? t("vote.hideNotes") : t("vote.showNotes")}
                        >
                          {isExpanded ? <IconChevronUp size={14} /> : <IconChevronDown size={14} />}
                        </ActionIcon>
                      )}
                    </Group>
                    {readonly && (
                      <Badge color={votes[cube.id] === "DESIRED" ? "green" : votes[cube.id] === "AVOID" ? "red" : "gray"}
                        variant="light" size="sm">
                        {votes[cube.id] || "NEUTRAL"}
                      </Badge>
                    )}
                  </Group>
                  {cube.cube_description?.startsWith("http") ? (
                    <Text size="xs" c="dimmed" component="a" href={cube.cube_description} target="_blank" style={{ textDecoration: "underline" }}>
                      {cube.cube_description}
                    </Text>
                  ) : cube.cube_description ? (
                    <Text size="xs" c="dimmed">{cube.cube_description}</Text>
                  ) : null}
                  {hasNotes && (
                    <Collapse in={isExpanded}>
                      <MarkdownNotes>{cube.cube_notes}</MarkdownNotes>
                    </Collapse>
                  )}
                  {!readonly && (
                    <Group gap={6} grow>
                      <ActionIcon color="red" variant={votes[cube.id] === "AVOID" ? "filled" : "subtle"} size="lg"
                        onClick={() => setVote(cube.id, "AVOID")}><IconThumbDown size={18} /></ActionIcon>
                      <ActionIcon color="gray" variant={votes[cube.id] === "NEUTRAL" ? "filled" : "subtle"} size="lg"
                        onClick={() => setVote(cube.id, "NEUTRAL")}><IconMinus size={18} /></ActionIcon>
                      <ActionIcon color="green" variant={votes[cube.id] === "DESIRED" ? "filled" : "subtle"} size="lg"
                        onClick={() => setVote(cube.id, "DESIRED")}><IconThumbUp size={18} /></ActionIcon>
                    </Group>
                  )}
                </Stack>
              </Paper>
            );
          })}
        </Stack>
      )}

      {!readonly && saveError && (
        <Alert color="red" icon={<IconAlertCircle size={16} />} mt="lg">{saveError}</Alert>
      )}
      {!readonly && <Button fullWidth mt="lg" loading={saving} onClick={save}>{t("vote.saveVotes")}</Button>}
      {readonly && <Button fullWidth mt="lg" variant="light" onClick={() => navigate(`/tournament/${id}`)}>{t("common.back")}</Button>}
    </Container>
  );
}

/** The server's text when it sent one, otherwise a fallback naming the failed save. */
function describeSaveError(err: unknown, failed: string, noConnection: string): string {
  if (err instanceof ApiError) {
    return err.message && err.message !== `HTTP ${err.status}` ? err.message : `${failed} (HTTP ${err.status})`;
  }
  if (err instanceof TypeError) return `${failed}: ${noConnection}`;
  return err instanceof Error && err.message ? `${failed}: ${err.message}` : failed;
}

function VoteButton({ icon, color, label, active, onClick }: {
  icon: React.ReactNode; color: string; label: string; active: boolean; onClick: () => void;
}) {
  return (
    <UnstyledButton onClick={onClick}
      style={{
        display: "flex", flexDirection: "column", alignItems: "center", gap: 4,
        padding: "12px 8px", borderRadius: 8, flex: 1,
        background: active ? `var(--mantine-color-${color}-filled)` : `var(--mantine-color-${color}-light)`,
        color: active ? "white" : `var(--mantine-color-${color}-light-color)`,
      }}>
      {icon}
      <Text size="xs" ta="center" style={{ color: "inherit" }}>{label}</Text>
    </UnstyledButton>
  );
}
