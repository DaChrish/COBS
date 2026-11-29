import { useState, useEffect, useRef } from "react";
import { Link, useParams, useNavigate } from "react-router-dom";
import { ActionIcon, Alert, Anchor, Box, Button, Container, Title, Text, Stack, Card, Group, Center, Loader, FileInput, Badge, Image, SimpleGrid } from "@mantine/core";
import { IconUpload, IconChevronLeft, IconChevronRight, IconTrophy, IconTrash, IconCamera, IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../hooks/useAuth";
import { usePhotoUpload, type PhotoType } from "../../hooks/usePhotoUpload";
import { useWebSocket } from "../../hooks/useWebSocket";
import { standingsRefreshKey, usePodStandings } from "../../hooks/usePodStandings";
import { ApiError, apiFetch } from "../../api/client";
import { describeFailure } from "../../utils/errors";
import { notifyError } from "../../utils/notify";
import { Timer } from "../../components/Timer";
import { hasTimer } from "../../utils/timer";
import { MatchCard } from "../../components/MatchCard";
import { MatchReportModal, ReportError } from "../../components/MatchReportModal";
import { PhotoViewer } from "../../components/PhotoViewer";
import { LazyImage } from "../../components/LazyImage";
import { PodStandingsTable } from "../../components/standings/PodStandingsTable";
import type { Draft, Match, PhotoItem, TournamentDetail } from "../../api/types";

type PhotoMap = Record<PhotoType, PhotoItem[]>;
const EMPTY_PHOTOS: PhotoMap = { POOL: [], DECK: [], RETURNED: [] };

/** How long a match report may take before the player gets a way out. */
const REPORT_TIMEOUT_MS = 15_000;

export function DraftPage() {
  const { id, round } = useParams<{ id: string; round: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { t } = useTranslation();
  const { data: tournament, refetch: refetchTournament } = useApi<TournamentDetail>(`/tournaments/${id}`);
  const { data: drafts, refetch: refetchDrafts } = useApi<Draft[]>(`/tournaments/${id}/drafts`);
  const draft = drafts?.find((d) => d.round_number === Number(round));
  const { data: matches, refetch: refetchMatches } = useApi<Match[]>(
    draft ? `/tournaments/${id}/drafts/${draft.id}/matches` : null
  );

  useWebSocket(id, (event) => {
    if (["pairings_ready", "match_reported", "timer_update", "draft_created", "status_changed", "reconnected",
      "round_reset", "draft_reset", "pod_changed"].includes(event.event)) {
      refetchMatches();
      refetchDrafts();
    }
    if (["status_changed", "player_dropped", "reconnected"].includes(event.event)) {
      refetchTournament();
    }
  });

  const [reportMatch, setReportMatch] = useState<Match | null>(null);
  // Casual tournaments have no photos; null until the tournament is known.
  const casual = tournament ? tournament.is_casual === true : null;

  // The reloaded matches show the open match as reported (by me, or settled):
  // nothing left to report, so the dialog closes like the report button goes.
  useEffect(() => {
    if (!reportMatch || !matches) return;
    const current = matches.find((m) => m.id === reportMatch.id);
    if (!current) return;
    const myId = tournament?.players.find((p) => p.user_id === user?.id)?.id;
    const iReported = current.player1_id === myId
      ? current.p1_reported_p1_wins !== null
      : current.player2_id === myId && current.p2_reported_p1_wins !== null;
    if (current.reported || current.has_conflict || iReported) setReportMatch(null);
  }, [reportMatch, matches, tournament, user?.id]);

  const [myPhotos, setMyPhotos] = useState<PhotoMap>(EMPTY_PHOTOS);
  const [photosLoaded, setPhotosLoaded] = useState(false);
  // Loading the own photos failed; stays until a load succeeds.
  const [photosError, setPhotosError] = useState(false);
  const [retryingPhotos, setRetryingPhotos] = useState(false);
  // Automatic reloads (every live event) notify only once per failure streak.
  const photosErrorNotified = useRef(false);
  const [fullscreenPhoto, setFullscreenPhoto] = useState<string | null>(null);

  // Another round: its photos are not known yet.
  useEffect(() => {
    setMyPhotos(EMPTY_PHOTOS);
    setPhotosLoaded(false);
    setPhotosError(false);
    photosErrorNotified.current = false;
  }, [id, draft?.id]);

  // Load existing photos
  useEffect(() => {
    if (!draft || casual !== false) return;
    let current = true;
    apiFetch<PhotoMap>(`/tournaments/${id}/drafts/${draft.id}/photos/mine`)
      .then((photos) => {
        if (!current) return;
        setMyPhotos({ POOL: photos.POOL ?? [], DECK: photos.DECK ?? [], RETURNED: photos.RETURNED ?? [] });
        setPhotosLoaded(true);
        setPhotosError(false);
        photosErrorNotified.current = false;
      })
      .catch((err) => {
        if (!current) return;
        setPhotosError(true);
        if (!photosErrorNotified.current) {
          photosErrorNotified.current = true;
          notifyError(describeFailure(err, t("draft.photosLoadFailed"), t));
        }
      });
    return () => {
      current = false;
    };
  }, [id, draft, casual]);

  const refreshPhotos = async () => {
    if (!draft) return;
    let photos: PhotoMap;
    try {
      photos = await apiFetch<PhotoMap>(`/tournaments/${id}/drafts/${draft.id}/photos/mine`);
    } catch (err) {
      setPhotosError(true);
      throw err;
    }
    setMyPhotos({ POOL: photos.POOL ?? [], DECK: photos.DECK ?? [], RETURNED: photos.RETURNED ?? [] });
    setPhotosLoaded(true);
    setPhotosError(false);
    photosErrorNotified.current = false;
  };

  // Explicit retry: the player asked, so a failure is reported again.
  const retryPhotos = async () => {
    setRetryingPhotos(true);
    try {
      await refreshPhotos();
    } catch (err) {
      notifyError(describeFailure(err, t("draft.photosLoadFailed"), t));
    } finally {
      setRetryingPhotos(false);
    }
  };

  const { upload, uploadFiles, deletePhoto } = usePhotoUpload({
    tournamentId: id ?? "",
    draftId: draft?.id,
    onChanged: refreshPhotos,
  });

  // The table of the own pod. It follows the matches and drops this page
  // already reloads on live events, so it needs no connection of its own.
  const myPlayerId = tournament?.players.find((p) => p.user_id === user?.id)?.id;
  const myPodId = draft?.pods.find((pod) =>
    pod.players.some((pp) => pp.tournament_player_id === myPlayerId)
  )?.id;
  const standingsKey = matches && tournament && myPodId
    ? standingsRefreshKey(matches.filter((m) => m.pod_id === myPodId), tournament.players)
    : undefined;
  const {
    pods: podStandings, error: podStandingsError, loading: podStandingsLoading,
  } = usePodStandings(id, myPodId ? draft?.id : null, standingsKey);

  // The drafts are loaded, but this one is gone (e.g. reset by the admin).
  if (drafts && !draft) {
    return (
      <Container size="sm">
        <Stack align="center" mt="xl" gap="sm">
          <Text>{t("draft.notFound")}</Text>
          <Anchor component={Link} to={`/tournament/${id}`}>{t("draft.backToTournament")}</Anchor>
        </Stack>
      </Container>
    );
  }
  if (!tournament || !draft) return <Center h="50vh"><Loader /></Center>;

  const myPlayer = tournament.players.find((p) => p.user_id === user?.id);
  const myPod = draft.pods.find((pod) =>
    pod.players.some((pp) => pp.tournament_player_id === myPlayer?.id)
  );
  const isDraftActive = draft.status === "ACTIVE";
  const photosErrorHint = (
    <Alert color="red" icon={<IconAlertCircle size={20} />} mb="md">
      <Group justify="space-between" gap="xs">
        <Text size="sm">{t("draft.photosLoadFailed")}</Text>
        <Button variant="light" color="red" size="xs" loading={retryingPhotos} onClick={retryPhotos}>
          {t("draft.photosRetry")}
        </Button>
      </Group>
    </Alert>
  );
  const myMatches = matches?.filter(
    (m) => m.player1_id === myPlayer?.id || m.player2_id === myPlayer?.id
  ) ?? [];

  // Reloads the matches in the background; a failure is reported, not thrown.
  const reloadMatches = () => {
    void refetchMatches().then((reloadError) => {
      if (reloadError) notifyError(t("matchReport.refreshFailed", { error: reloadError }));
    });
  };

  // Rejects if the report did not go through, so the dialog stays open and
  // shows why; resolves (and the dialog closes) once the server confirmed it.
  const handleReport = async (myWins: number, oppWins: number) => {
    if (!reportMatch || !myPlayer || !draft) throw new ReportError(t("matchReport.notSent"));
    const isP1 = reportMatch.player1_id === myPlayer.id;
    // Without an answer the player would be stuck in the locked dialog.
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), REPORT_TIMEOUT_MS);
    try {
      await apiFetch(`/tournaments/${id}/drafts/${draft.id}/matches/${reportMatch.id}/report`, {
        method: "POST",
        body: JSON.stringify({
          player1_wins: isP1 ? myWins : oppWins,
          player2_wins: isP1 ? oppWins : myWins,
        }),
        signal: controller.signal,
      });
    } catch (err) {
      if (controller.signal.aborted) {
        // The report may have arrived anyway; the reload shows it (and then
        // closes the dialog).
        reloadMatches();
        throw new ReportError(t("matchReport.timeout"));
      }
      // A rejection may mean the match was settled meanwhile (e.g. "Match
      // already finalized" on a second try); the reload shows that and then
      // closes the dialog. Otherwise it stays open with the server's message.
      if (err instanceof ApiError) reloadMatches();
      throw err;
    } finally {
      clearTimeout(timeout);
    }
    reloadMatches();
  };

  return (
    <Container size="sm">
      <Group justify="space-between" mb="md" align="center">
        <Group gap="xs" align="center">
          <ActionIcon variant="subtle" size="lg"
            disabled={!round || Number(round) <= 1}
            onClick={() => navigate(`/tournament/${id}/draft/${Number(round) - 1}`)}>
            <IconChevronLeft size={20} />
          </ActionIcon>
          <Title order={3}>Draft {round}</Title>
          <ActionIcon variant="subtle" size="lg"
            disabled={!drafts || Number(round) >= drafts.length}
            onClick={() => navigate(`/tournament/${id}/draft/${Number(round) + 1}`)}>
            <IconChevronRight size={20} />
          </ActionIcon>
        </Group>
        <Button variant="light" size="sm" leftSection={<IconTrophy size={16} />}
          onClick={() => navigate(`/tournament/${id}/standings`)}>
          {t("draft.standings")}
        </Button>
      </Group>

      {!casual && isDraftActive && myMatches.length === 0 && !photosLoaded && (
        photosError ? photosErrorHint : <Center mb="md"><Loader size="sm" /></Center>
      )}

      {!casual && isDraftActive && myMatches.length === 0 && photosLoaded && (myPhotos.POOL.length === 0 || myPhotos.DECK.length === 0) && (
        <Alert
          color="yellow"
          icon={<IconCamera size={20} />}
          mb="md"
          title={t("draft.uploadReminderTitle")}
        >
          <Stack gap="xs">
            <Text size="sm">
              {t("draft.uploadReminderBody", {
                missing: [
                  myPhotos.POOL.length === 0 ? "POOL" : null,
                  myPhotos.DECK.length === 0 ? "DECK" : null,
                ].filter(Boolean).join(" + "),
              })}
            </Text>
            <Button
              variant="light"
              color="yellow"
              size="xs"
              leftSection={<IconUpload size={14} />}
              onClick={() => document.getElementById("photos-section")?.scrollIntoView({ behavior: "smooth", block: "start" })}
              style={{ alignSelf: "flex-start" }}
            >
              {t("draft.uploadReminderAction")}
            </Button>
          </Stack>
        </Alert>
      )}

      {myPod && hasTimer(myPod) && <Timer endsAt={myPod.timer_ends_at} pausedRemaining={myPod.timer_paused_remaining} />}

      {myPod && (() => {
        const tc = tournament.cubes.find((c) => c.cube_name === myPod.cube_name);
        return (
          <Card withBorder mb="md" padding={0} radius="md">
            {tc?.cube_image_url && (
              <div style={{ position: "relative" }}>
                <Image src={tc.cube_image_url} h={120} fit="cover" />
                {tc.cube_artist && (
                  <Text size="xs" c="white" style={{ position: "absolute", bottom: 4, right: 8, textShadow: "0 0 8px rgba(0,0,0,0.7)" }}>
                    {tc.cube_artist}
                  </Text>
                )}
              </div>
            )}
            <Stack p="md" gap="xs">
              <Text size="sm" c="dimmed" tt="uppercase">{t("draft.yourPod")}</Text>
              <Text fw={600} size="lg">{myPod.cube_name}</Text>
              <Text size="sm" c="dimmed">
                Pod {myPod.pod_number} · Seat {myPod.players.find((p) => p.tournament_player_id === myPlayer?.id)?.seat_number} · {t("dashboard.playerCount", { count: myPod.pod_size })}
              </Text>
              <Group mt="xs" gap="xs">
                {myPod.players.map((pp) => (
                  <Text key={pp.tournament_player_id} size="xs" c="dimmed">
                    {pp.seat_number}. {pp.username}
                  </Text>
                ))}
              </Group>
            </Stack>
          </Card>
        );
      })()}

      <Text fw={500} mb="xs" c="dimmed" size="sm" tt="uppercase">{t("draft.matches")}</Text>
      {myMatches.length > 0 ? (
        <Stack gap="sm" mb="md">
          {(() => {
            const rounds = [...new Set(myMatches.map((m) => m.swiss_round))].sort();
            return rounds.map((round) => {
              const roundMatches = myMatches.filter((m) => m.swiss_round === round);
              return (
                <Stack key={round} gap="xs">
                  {rounds.length > 1 && <Text size="xs" c="dimmed" fw={600}>Swiss {round}</Text>}
                  {roundMatches.map((m) => (
                    <MatchCard key={m.id} match={m} myPlayerId={myPlayer?.id} onReport={setReportMatch} tableNumber={m.table_number ?? undefined}
                      needsCheckoutPhoto={!casual && photosLoaded && m.swiss_round >= 3 && myPhotos.RETURNED.length === 0} />
                  ))}
                </Stack>
              );
            });
          })()}
        </Stack>
      ) : (
        <Card withBorder mb="md" padding="md" radius="md" bg="var(--mantine-color-blue-light)">
          <Group gap="xs" align="center">
            <Loader size="xs" />
            <Text size="sm">{t("draft.waitingForPairings")}</Text>
          </Group>
        </Card>
      )}

      {myPod && (() => {
        const myPodTable = podStandings?.find((p) => p.pod_id === myPod.id);
        return (
          <>
            <Text fw={500} mb="xs" c="dimmed" size="sm" tt="uppercase">{t("podStandings.title")}</Text>
            {podStandingsError && (
              <Alert color="red" icon={<IconAlertCircle size={20} />} mb="md" title={t("podStandings.loadFailed")}>
                {podStandingsError}
              </Alert>
            )}
            {podStandingsLoading && <Center mb="md"><Loader size="sm" /></Center>}
            {myPodTable && (
              <Box mb="md">
                <PodStandingsTable entries={myPodTable.entries} highlightPlayerId={myPlayer?.id} />
              </Box>
            )}
          </>
        );
      })()}

      {!casual && (
        <>
          <Text id="photos-section" fw={500} mb="xs" c="dimmed" size="sm" tt="uppercase">{t("draft.photos")}</Text>
          {/* Shown once: up top while the upload reminder would be there, else here. */}
          {photosError && !(isDraftActive && myMatches.length === 0 && !photosLoaded) && photosErrorHint}
          <Stack gap="xs">
            {(["POOL", "DECK", "RETURNED"] as const).map((type) => {
              const items = myPhotos[type];
              const count = items.length;
              const uploadingHere = upload?.type === type;
              return (
                <Card key={type} withBorder padding="sm" radius="md">
                  <Stack gap="xs">
                    <Group gap="xs" align="center">
                      <Text size="sm" fw={500}>{type}</Text>
                      {type === "RETURNED" && (
                        <Text size="xs" c="dimmed">{t("draft.afterLastRound")}</Text>
                      )}
                      {!photosLoaded ? (
                        !photosError && <Loader size="xs" />
                      ) : count > 0 ? (
                        <Badge color="green" size="xs" variant="light">{count}</Badge>
                      ) : (
                        <Badge color="gray" size="xs" variant="light">{t("common.missing")}</Badge>
                      )}
                      {uploadingHere && (
                        <Group gap={6} align="center">
                          <Loader size="xs" />
                          <Text size="xs" c="dimmed">
                            {t("draft.uploadProgress", { done: upload.done + 1, total: upload.total })}
                          </Text>
                        </Group>
                      )}
                    </Group>
                    {isDraftActive && (
                      <FileInput
                        size="md"
                        multiple
                        // A new [] on every render makes Mantine clear the native input,
                        // so the same file can be chosen again (DraftPage.test.tsx).
                        value={[]}
                        clearable={false}
                        placeholder={count > 0 ? t("draft.addMore") : t("draft.upload")}
                        accept="image/*"
                        leftSection={<IconUpload size={18} />}
                        onChange={(f) => uploadFiles(f ?? [], type)}
                        disabled={upload !== null}
                      />
                    )}
                  </Stack>
                  {count > 0 && (
                    <SimpleGrid cols={{ base: 2, sm: 3 }} spacing="xs" mt="xs">
                      {items.map((item) => (
                        <div key={item.id} style={{ position: "relative" }}>
                          <LazyImage
                            src={`/api${item.url}`}
                            radius="md"
                            fit="cover"
                            h={120}
                            style={{ cursor: "pointer" }}
                            onClick={() => setFullscreenPhoto(`/api${item.url}`)}
                          />
                          {isDraftActive && (
                            <ActionIcon
                              size="sm"
                              variant="filled"
                              color="dark"
                              opacity={0.75}
                              style={{ position: "absolute", top: 4, right: 4 }}
                              aria-label={t("common.delete")}
                              disabled={upload !== null}
                              onClick={() => deletePhoto(item.id)}
                            >
                              <IconTrash size={14} />
                            </ActionIcon>
                          )}
                        </div>
                      ))}
                    </SimpleGrid>
                  )}
                </Card>
              );
            })}
          </Stack>
        </>
      )}

      <PhotoViewer src={fullscreenPhoto} onClose={() => setFullscreenPhoto(null)} />

      <MatchReportModal
        opened={!!reportMatch}
        onClose={() => setReportMatch(null)}
        opponentName={
          reportMatch
            ? (reportMatch.player1_id === myPlayer?.id
                ? reportMatch.player2_username
                : reportMatch.player1_username) ?? ""
            : ""
        }
        onSubmit={handleReport}
      />
    </Container>
  );
}
