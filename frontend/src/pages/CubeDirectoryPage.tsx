import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Center, Container, Group, Image, Loader, Paper, Stack, Text, TextInput, Title,
} from "@mantine/core";
import { useDebouncedValue } from "@mantine/hooks";
import { IconSearch } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { useApi } from "../hooks/useApi";
import type { Cube } from "../api/types";

const SEARCH_PAUSE_MS = 250;

// Public list of all cubes; each links to its cube page.
export function CubeDirectoryPage() {
  const { t } = useTranslation();
  const [search, setSearch] = useState("");
  const [debouncedSearch] = useDebouncedValue(search.trim(), SEARCH_PAUSE_MS);
  const { data: cubes, error, loading } = useApi<Cube[]>(
    debouncedSearch ? `/cubes?q=${encodeURIComponent(debouncedSearch)}` : "/cubes",
  );

  return (
    <Container size="sm" py="md">
      <Stack>
        <Title order={2}>{t("cubes.title")}</Title>
        <TextInput
          aria-label={t("cubes.search")}
          placeholder={t("cubes.search")}
          leftSection={<IconSearch size={16} />}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {loading && <Center py="md"><Loader /></Center>}
        {error && <Text c="red">{error}</Text>}
        {cubes && cubes.length === 0 && <Text c="dimmed">{t("cubes.noResults")}</Text>}
        {cubes?.map((cube) => (
          <Paper key={cube.id} withBorder p="sm" radius="md" component={Link} to={`/cubes/${cube.id}`}
            style={{ textDecoration: "none", color: "inherit" }}>
            <Group gap="sm" wrap="nowrap">
              {cube.image_url && (
                <Image src={cube.image_url} alt="" w={48} h={48} radius="sm" fit="cover" style={{ flexShrink: 0 }} />
              )}
              <div style={{ minWidth: 0 }}>
                <Text fw={500} style={{ overflowWrap: "anywhere" }}>{cube.name}</Text>
                {cube.owner && (
                  <Text size="xs" c="dimmed" style={{ overflowWrap: "anywhere" }}>
                    {t("cubePage.owner", { username: cube.owner.username })}
                  </Text>
                )}
              </div>
            </Group>
          </Paper>
        ))}
      </Stack>
    </Container>
  );
}
