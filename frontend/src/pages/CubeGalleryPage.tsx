import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Container, Title, Text, Stack, Group, Center, Loader, Image, Button, Paper, SimpleGrid, Badge, Anchor,
} from "@mantine/core";
import { IconDownload } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { useApi } from "../hooks/useApi";
import { MarkdownNotes } from "../components/MarkdownNotes";
import { PhotoViewer } from "../components/PhotoViewer";
import { LazyImage } from "../components/LazyImage";
import type { CubePhotoGallery } from "../api/types";

// Public, unauthenticated page reachable via the unguessable tournament/cube
// UUIDs. The backend only serves it for FINISHED tournaments (404 otherwise).
export function CubeGalleryPage() {
  const { tournamentId, cubeId } = useParams<{ tournamentId: string; cubeId: string }>();
  const { t } = useTranslation();
  const { data, error, loading } = useApi<CubePhotoGallery>(
    `/tournaments/${tournamentId}/cubes/${cubeId}/photos`
  );
  const [viewer, setViewer] = useState<string | null>(null);

  if (loading) return <Center h="50vh"><Loader /></Center>;
  if (error || !data) {
    return (
      <Container size="sm" py="xl">
        <Text c="dimmed" ta="center">{t("cubeGallery.notAvailable")}</Text>
      </Container>
    );
  }

  const { cube, players } = data;
  const zipUrl = `/api/tournaments/${tournamentId}/cubes/${cubeId}/photos.zip`;
  const withPhotos = players.filter((p) => p.photos.length > 0);

  return (
    <Container size="md" py="md">
      <PhotoViewer src={viewer} onClose={() => setViewer(null)} />
      <Stack>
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
        <Group justify="space-between" align="center" wrap="nowrap">
          <Title order={2}>{cube.name}</Title>
          {withPhotos.length > 0 && (
            <Button component="a" href={zipUrl} download leftSection={<IconDownload size={16} />}>
              {t("cubeGallery.downloadAll")}
            </Button>
          )}
        </Group>
        <Anchor component={Link} to={`/cubes/${cubeId}`} size="sm">
          {t("cubeGallery.allUsages")}
        </Anchor>
        {cube.notes && <MarkdownNotes>{cube.notes}</MarkdownNotes>}

        {withPhotos.length === 0 && <Text c="dimmed">{t("cubeGallery.noPhotos")}</Text>}

        {withPhotos.map((p) => (
          <Paper key={p.username} withBorder p="sm" radius="md">
            <Group mb="xs" gap="xs">
              <Text fw={600}>{p.username}</Text>
              <Badge variant="light" size="sm">{p.record}</Badge>
            </Group>
            <SimpleGrid cols={{ base: 3, sm: 4, md: 6 }} spacing="xs">
              {p.photos.map((ph) => (
                <Stack key={ph.url} gap={2} align="center">
                  <LazyImage
                    src={`/api${ph.url}`}
                    h={90}
                    radius="sm"
                    style={{ cursor: "pointer" }}
                    onClick={() => setViewer(`/api${ph.url}`)}
                  />
                  <Text size="xs" c="dimmed">{ph.type}</Text>
                </Stack>
              ))}
            </SimpleGrid>
          </Paper>
        ))}
      </Stack>
    </Container>
  );
}
