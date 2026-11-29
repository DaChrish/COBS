import { useState } from "react";
import { Link, useParams, useNavigate } from "react-router-dom";
import {
  Container, Title, Text, Stack, Group, Center, Loader, Paper, Button, Collapse, ActionIcon, Image,
} from "@mantine/core";
import { IconArrowLeft, IconPhoto, IconChevronDown, IconChevronUp, IconExternalLink } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { useApi } from "../../hooks/useApi";
import { MarkdownNotes } from "../../components/MarkdownNotes";
import type { TournamentDetail } from "../../api/types";

// Player-facing cube reference. Visible throughout the tournament; the photo
// gallery per cube is only linked once the tournament is FINISHED.
export function CubeListPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { t } = useTranslation();
  const { data: tournament, loading } = useApi<TournamentDetail>(`/tournaments/${id}`);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  if (loading || !tournament) return <Center h="50vh"><Loader /></Center>;
  const finished = tournament.status === "FINISHED";

  return (
    <Container size="sm">
      <Group justify="space-between" mb="md">
        <Title order={3}>{t("cubeGallery.title")}</Title>
        <Button variant="subtle" leftSection={<IconArrowLeft size={16} />}
          onClick={() => navigate(`/tournament/${id}`)}>
          {t("common.back")}
        </Button>
      </Group>

      <Stack gap="xs">
        {tournament.cubes.map((cube) => {
          const isExpanded = expanded[cube.id] ?? false;
          const hasNotes = !!cube.cube_notes;
          return (
            <Paper key={cube.id} withBorder p="sm" radius="md">
              <Stack gap="xs">
                <Group justify="space-between" wrap="nowrap">
                  <Group gap="xs" wrap="nowrap" style={{ flex: 1, minWidth: 0 }}>
                    {cube.cube_image_url && (
                      <Image src={cube.cube_image_url} w={40} h={40} radius="sm" fit="cover" style={{ flexShrink: 0 }} />
                    )}
                    <Text fw={500} truncate>{cube.cube_name}</Text>
                    {hasNotes && (
                      <ActionIcon size="sm" variant="subtle"
                        onClick={() => setExpanded((p) => ({ ...p, [cube.id]: !isExpanded }))}
                        aria-label={cube.cube_name}>
                        {isExpanded ? <IconChevronUp size={14} /> : <IconChevronDown size={14} />}
                      </ActionIcon>
                    )}
                  </Group>
                  <Group gap="xs" wrap="nowrap" style={{ flexShrink: 0 }}>
                    {finished && (
                      <Button size="xs" variant="light" leftSection={<IconPhoto size={14} />}
                        onClick={() => navigate(`/cube/${id}/${cube.cube_id}`)}>
                        {t("cubeGallery.viewPhotos")}
                      </Button>
                    )}
                    <ActionIcon variant="subtle" component={Link} to={`/cubes/${cube.cube_id}`}
                      title={t("cubeGallery.cubePage")} aria-label={t("cubeGallery.cubePage")}>
                      <IconExternalLink size={16} />
                    </ActionIcon>
                  </Group>
                </Group>
                {hasNotes && (
                  <Collapse in={isExpanded}>
                    <MarkdownNotes>{cube.cube_notes}</MarkdownNotes>
                  </Collapse>
                )}
              </Stack>
            </Paper>
          );
        })}
      </Stack>

      {!finished && (
        <Text size="sm" c="dimmed" mt="md">{t("cubeGallery.photosWhenFinished")}</Text>
      )}
    </Container>
  );
}
