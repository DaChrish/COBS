import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Accordion, Alert, Anchor, Button, Center, Container, Group, Image, Loader, Paper, SimpleGrid, Stack, Text, Title,
} from "@mantine/core";
import { IconAlertCircle, IconArrowLeft, IconDownload, IconEdit, IconPhoto } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { useApi } from "../hooks/useApi";
import { useAuth } from "../hooks/useAuth";
import { MarkdownNotes } from "../components/MarkdownNotes";
import { PhotoViewer } from "../components/PhotoViewer";
import { LazyImage } from "../components/LazyImage";
import { CubeEditModal } from "../components/cubes/CubeEditModal";
import { ApiError } from "../api/client";
import type { Cube, CubeDeck, CubeOverview } from "../api/types";
import { describeFailure } from "../utils/errors";
import { notifyError } from "../utils/notify";

/** Decks in rank order, split into one group per place. */
function groupByRank(decks: CubeDeck[]): { rank: number; decks: CubeDeck[] }[] {
  const groups: { rank: number; decks: CubeDeck[] }[] = [];
  for (const deck of decks) {
    const last = groups[groups.length - 1];
    if (last && last.rank === deck.rank) last.decks.push(deck);
    else groups.push({ rank: deck.rank, decks: [deck] });
  }
  return groups;
}

// Public page of one cube across all finished, non-test tournaments. Next to
// a photo only the username; tournament, draft and pod are in the viewer.
export function CubePage() {
  const { cubeId } = useParams<{ cubeId: string }>();
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const { data, failure, loading, refetch } = useApi<CubeOverview>(`/cubes/${cubeId}/overview`);
  const [viewer, setViewer] = useState<{ src: string; caption: string } | null>(null);
  const [editing, setEditing] = useState(false);

  const canEdit = !!data && !!user && (user.can_create_tournaments || user.id === data.cube.owner?.id);
  // The editor needs the full cube (max players, CubeCobra id), not the public head.
  const {
    data: fullCube, failure: cubeFailure, loading: cubeLoading, refetch: refetchCube,
  } = useApi<Cube>(canEdit ? `/cubes/${cubeId}` : null);

  // Each failed attempt is a new error object, so every one is reported.
  useEffect(() => {
    if (cubeFailure) notifyError(describeFailure(cubeFailure, t("cubePage.editLoadFailed"), t));
  }, [cubeFailure, t]);

  if (loading) return <Center h="50vh"><Loader /></Center>;
  if (!data) {
    if (failure instanceof ApiError && failure.status === 404) {
      return (
        <Container size="sm" py="xl">
          <Text c="dimmed" ta="center">{t("cubePage.notFound")}</Text>
        </Container>
      );
    }
    return (
      <Container size="sm" py="xl">
        <Alert color="red" icon={<IconAlertCircle size={16} />}>
          <Stack gap="xs" align="flex-start">
            <Text size="sm">{describeFailure(failure, t("cubePage.loadFailed"), t)}</Text>
            <Button size="xs" variant="light" color="red" onClick={() => refetch()}>
              {t("auth.retry")}
            </Button>
          </Stack>
        </Alert>
      </Container>
    );
  }

  const { cube, usages, votes, vote_totals, decks, totals } = data;
  const voteCount = vote_totals.desired + vote_totals.neutral + vote_totals.avoid;
  const figures = [
    { label: t("cubePage.tournaments"), value: totals.tournaments },
    { label: t("cubePage.pods"), value: totals.pods },
    { label: t("cubePage.players"), value: totals.players },
    { label: t("cubePage.votes"), value: voteCount },
  ];

  const onSaved = async () => {
    setEditing(false);
    // A failed overview reload keeps the old data on screen, so say so.
    const reloadError = await refetch();
    if (reloadError) notifyError(`${t("cubePage.loadFailed")}: ${reloadError}`);
    await refetchCube();
  };

  // Without the full cube (its load failed) a click tries again first.
  const startEditing = async () => {
    if (fullCube) { setEditing(true); return; }
    if ((await refetchCube()) === null) setEditing(true);
  };

  return (
    <Container size="md" py="md">
      <PhotoViewer src={viewer?.src ?? null} caption={viewer?.caption} onClose={() => setViewer(null)} />
      {user && (
        <CubeEditModal
          cube={fullCube}
          opened={editing && fullCube !== null}
          onClose={() => setEditing(false)}
          onSaved={onSaved}
          canChangeOwner={user.can_create_tournaments}
        />
      )}
      <Stack>
        <Anchor component={Link} to="/cubes" size="sm">
          <Group gap={4} wrap="nowrap">
            <IconArrowLeft size={14} />
            {t("cubePage.allCubes")}
          </Group>
        </Anchor>
        {cube.image_url && (
          <div style={{ position: "relative" }}>
            <Image src={cube.image_url} height={200} alt={cube.name} radius="md" />
            {cube.artist && (
              <Text size="xs" c="white" style={{ position: "absolute", bottom: 4, right: 8, textShadow: "0 0 8px rgba(0,0,0,0.7)" }}>
                {cube.artist}
              </Text>
            )}
          </div>
        )}
        <Group justify="space-between" align="center" wrap="wrap" gap="xs">
          <Title order={2} style={{ overflowWrap: "anywhere" }}>{cube.name}</Title>
          <Group gap="xs" wrap="wrap">
            {canEdit && (
              <Button variant="light" leftSection={<IconEdit size={16} />}
                loading={cubeLoading} onClick={startEditing}>
                {t("cubePage.edit")}
              </Button>
            )}
            {usages.length > 0 && (
              <Button component="a" href={`/api/cubes/${cubeId}/overview.zip`} download
                leftSection={<IconDownload size={16} />}>
                {t("cubePage.downloadZip")}
              </Button>
            )}
          </Group>
        </Group>
        {cube.owner && (
          <Text size="sm" c="dimmed" style={{ overflowWrap: "anywhere" }}>
            {t("cubePage.owner", { username: cube.owner.username })}
          </Text>
        )}
        {cube.notes && <MarkdownNotes>{cube.notes}</MarkdownNotes>}

        {usages.length === 0 ? (
          <Text c="dimmed">{t("cubePage.noUsages")}</Text>
        ) : (
          <>
            <SimpleGrid cols={{ base: 2, sm: 4 }} spacing="xs">
              {figures.map((f) => (
                <Paper key={f.label} withBorder p="xs" radius="md">
                  <Text size="xs" c="dimmed">{f.label}</Text>
                  <Text fw={700} size="lg">{f.value}</Text>
                </Paper>
              ))}
            </SimpleGrid>

            <Accordion variant="separated" multiple>
              <Accordion.Item value="usages">
                <Accordion.Control>{t("cubePage.usages")}</Accordion.Control>
                <Accordion.Panel>
                  <Stack gap="xs">
                    {usages.map((u) => (
                      <Group key={`${u.tournament_id}-${u.draft_round}-${u.pod_number}`}
                        justify="space-between" wrap="nowrap" gap="xs">
                        <div style={{ minWidth: 0 }}>
                          <Text size="sm" style={{ overflowWrap: "anywhere" }}>
                            {t("cubePage.usage", { tournament: u.tournament_name, draft: u.draft_round, pod: u.pod_number })}
                          </Text>
                          <Text size="xs" c="dimmed">
                            {t("cubePage.usageMeta", {
                              date: new Date(u.date).toLocaleDateString(i18n.language),
                              count: u.player_count,
                            })}
                          </Text>
                        </div>
                        <Button component={Link} to={`/cube/${u.tournament_id}/${cubeId}`}
                          size="xs" variant="light" leftSection={<IconPhoto size={14} />}
                          style={{ flexShrink: 0 }}>
                          {t("cubePage.photos")}
                        </Button>
                      </Group>
                    ))}
                  </Stack>
                </Accordion.Panel>
              </Accordion.Item>
              {votes.length > 0 && (
                <Accordion.Item value="votes">
                  <Accordion.Control>{t("cubePage.votesByTournament")}</Accordion.Control>
                  <Accordion.Panel>
                    <Stack gap="xs">
                      {votes.map((v) => (
                        <div key={v.tournament_id}>
                          <Text size="sm" style={{ overflowWrap: "anywhere" }}>{v.tournament_name}</Text>
                          <Text size="xs" c="dimmed">
                            {t("vote.desired")} {v.desired} · {t("vote.neutral")} {v.neutral} · {t("vote.avoid")} {v.avoid}
                          </Text>
                        </div>
                      ))}
                    </Stack>
                  </Accordion.Panel>
                </Accordion.Item>
              )}
            </Accordion>
          </>
        )}

        {decks.length > 0 && <Title order={3}>{t("cubePage.decks")}</Title>}
        {groupByRank(decks).map((group) => {
          const headingId = `cube-place-${group.rank}`;
          return (
            <section key={group.rank} aria-labelledby={headingId}>
              <Title order={4} id={headingId} mb="xs">{t("cubePage.place", { rank: group.rank })}</Title>
              <SimpleGrid cols={{ base: 2, sm: 3, md: 4 }} spacing="xs">
                {group.decks.map((deck) => (
                  <Stack key={deck.url} gap={2} align="center">
                    <LazyImage
                      src={`/api${deck.url}`}
                      alt={deck.username}
                      h={140}
                      radius="sm"
                      fit="cover"
                      style={{ cursor: "pointer" }}
                      onClick={() => setViewer({
                        src: `/api${deck.url}`,
                        caption: t("cubePage.caption", {
                          tournament: deck.tournament_name, draft: deck.draft_round, pod: deck.pod_number,
                        }),
                      })}
                    />
                    <Text size="xs" ta="center" style={{ overflowWrap: "anywhere" }}>{deck.username}</Text>
                  </Stack>
                ))}
              </SimpleGrid>
            </section>
          );
        })}
      </Stack>
    </Container>
  );
}
