import { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Container,
  Title,
  Table,
  Badge,
  Button,
  Group,
  Modal,
  TextInput,
  NumberInput,
  Stack,
  ScrollArea,
  Select,
  Switch,
  ActionIcon,
  Text,
} from "@mantine/core";
import { IconPlus, IconTestPipe, IconCube, IconX, IconAdjustments, IconSitemap } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { useApi } from "../../hooks/useApi";
import { meets, useAuth } from "../../hooks/useAuth";
import { useIsMobile } from "../../hooks/useIsMobile";
import { apiFetch } from "../../api/client";
import { notifyError } from "../../utils/notify";
import { describeError } from "../../utils/errors";
import type { Tournament, Cube, Area } from "../../api/types";

/** Longest tournament name the server accepts (after trimming). */
const MAX_TOURNAMENT_NAME = 200;

const STATUS_COLORS: Record<string, string> = {
  SETUP: "gray",
  VOTING: "blue",
  DRAFTING: "orange",
  FINISHED: "green",
};

export function AdminOverview() {
  const { t } = useTranslation();
  const isMobile = useIsMobile();
  const { data: tournaments, refetch } = useApi<Tournament[]>("/tournaments");
  const { data: allCubes } = useApi<Cube[]>("/cubes");
  const { user } = useAuth();
  const canCreate = !!user?.can_create_tournaments;
  const isSysadmin = !!user?.is_sysadmin;
  // Only who may create a tournament needs the areas to put it in.
  const { data: areas, error: areasError } = useApi<Area[]>(canCreate ? "/areas" : null);
  const navigate = useNavigate();
  const [createOpen, setCreateOpen] = useState(false);
  const [testOpen, setTestOpen] = useState(false);
  const [name, setName] = useState("");
  const [maxRounds, setMaxRounds] = useState(3);
  const [selectedCubeIds, setSelectedCubeIds] = useState<string[]>([]);
  // A casual tournament has exactly one cube, chosen here.
  const [casual, setCasual] = useState(false);
  const [casualCubeId, setCasualCubeId] = useState<string | null>(null);
  const [numPlayers, setNumPlayers] = useState(16);
  const [numCubes, setNumCubes] = useState(4);
  const [seed, setSeed] = useState<number | undefined>();
  const [loading, setLoading] = useState(false);
  const [areaId, setAreaId] = useState<string | null>(null);

  // A sysadmin may create in every area, everyone else only where they have a role.
  const areaOptions = (areas ?? [])
    .filter((a) => isSysadmin || a.my_role !== null)
    .map((a) => ({ value: a.id, label: a.name }));
  const chosenArea = areaId ?? (areaOptions.length === 1 ? areaOptions[0].value : null);

  const createTournament = async () => {
    setLoading(true);
    try {
      const t = await apiFetch<Tournament>("/tournaments", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim() || "Neues Turnier",
          max_rounds: maxRounds,
          cube_ids: casual ? [casualCubeId] : selectedCubeIds,
          is_casual: casual,
          area_id: chosenArea,
        }),
      });
      setCreateOpen(false);
      setName("");
      setSelectedCubeIds([]);
      setCasual(false);
      setCasualCubeId(null);
      setMaxRounds(3);
      setAreaId(null);
      navigate(`/admin/tournament/${t.id}`);
    } catch (e) {
      notifyError(describeError(e, t));
    } finally {
      setLoading(false);
    }
  };

  const createTestTournament = async () => {
    setLoading(true);
    try {
      const t = await apiFetch<{ tournament_id: string }>("/test/tournament", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim() || "Test Tournament",
          num_players: numPlayers,
          num_cubes: numCubes,
          seed: seed ?? null,
        }),
      });
      setTestOpen(false);
      setName("");
      navigate(`/admin/tournament/${t.tournament_id}`);
    } catch (e) {
      notifyError(describeError(e, t));
    } finally {
      setLoading(false);
    }
  };

  // suppress unused warning — refetch available if needed
  void refetch;

  return (
    <Container size="lg">
      <Group justify="space-between" mb="lg">
        <Title order={2}>{t("admin.tournaments")}</Title>
        <Group wrap="wrap">
          <Button
            variant="subtle"
            leftSection={<IconAdjustments size={16} />}
            onClick={() => navigate("/admin/optimizer")}
          >
            {t("admin.optimizer")}
          </Button>
          {user && meets(user, "areas") && (
            <Button
              variant="subtle"
              leftSection={<IconSitemap size={16} />}
              onClick={() => navigate("/admin/areas")}
            >
              {t("admin.areas")}
            </Button>
          )}
          {canCreate && (
            <Button
              variant="subtle"
              leftSection={<IconCube size={16} />}
              onClick={() => navigate("/admin/cubes")}
            >
              {t("common.cubes")}
            </Button>
          )}
          {isSysadmin && (
            <Button
              leftSection={<IconTestPipe size={16} />}
              variant="light"
              onClick={() => setTestOpen(true)}
            >
              {t("admin.testTournament")}
            </Button>
          )}
          {canCreate && (
            <Button
              leftSection={<IconPlus size={16} />}
              onClick={() => setCreateOpen(true)}
            >
              {t("admin.newTournament")}
            </Button>
          )}
        </Group>
      </Group>

      <ScrollArea>
        <Table striped highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t("common.name")}</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>{t("admin.area")}</Table.Th>
              <Table.Th ta="right">{t("common.players")}</Table.Th>
              <Table.Th ta="right">{t("common.cubes")}</Table.Th>
              <Table.Th>{t("admin.joinCode")}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {tournaments?.map((tr) => (
              <Table.Tr
                key={tr.id}
                style={{ cursor: "pointer" }}
                onClick={() => navigate(`/admin/tournament/${tr.id}`)}
              >
                <Table.Td fw={500}>{tr.name}</Table.Td>
                <Table.Td>
                  <Badge color={STATUS_COLORS[tr.status]}>{tr.status}</Badge>
                </Table.Td>
                <Table.Td>{tr.area_name}</Table.Td>
                <Table.Td ta="right">{tr.player_count}</Table.Td>
                <Table.Td ta="right">{tr.cube_count}</Table.Td>
                <Table.Td ff="monospace">{tr.join_code}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </ScrollArea>

      {/* Create Tournament Modal */}
      <Modal
        opened={createOpen}
        onClose={() => setCreateOpen(false)}
        title={t("admin.newTournament")}
        size="md"
        fullScreen={isMobile}
      >
        <Stack>
          <TextInput
            label={t("common.name")}
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={MAX_TOURNAMENT_NAME}
          />
          <Select
            label={t("admin.area")}
            required
            data={areaOptions}
            value={chosenArea}
            onChange={setAreaId}
            error={areasError}
          />
          <Switch
            label={t("admin.casual")}
            checked={casual}
            onChange={(e) => {
              const on = e.currentTarget.checked;
              setCasual(on);
              // One draft is the usual casual evening; the field stays editable.
              setMaxRounds(on ? 1 : 3);
            }}
          />
          <NumberInput
            label={t("admin.maxDrafts")}
            value={maxRounds}
            onChange={(v) => setMaxRounds(Number(v))}
            min={1}
            max={10}
          />
          {casual ? (
            <Select
              label={t("admin.casualCube")}
              required
              data={allCubes?.map((c) => ({ value: c.id, label: c.name })) ?? []}
              searchable
              value={casualCubeId}
              onChange={setCasualCubeId}
            />
          ) : (
            <div>
              <Text size="sm" fw={500} mb={4}>
                {t("common.cubes")}
              </Text>
              {selectedCubeIds.length === 0 && (
                <Text size="sm" c="dimmed" mb="xs">
                  {t("admin.noCubesSelected")}
                </Text>
              )}
              <Stack gap={4} mb="xs">
                {selectedCubeIds.map((id) => {
                  const cube = allCubes?.find((c) => c.id === id);
                  return cube ? (
                    <Group
                      key={id}
                      justify="space-between"
                      px="xs"
                      py={2}
                      style={{
                        borderRadius: 4,
                        background: "var(--mantine-color-default-hover)",
                      }}
                    >
                      <Text size="sm">{cube.name}</Text>
                      <ActionIcon
                        size="xs"
                        variant="subtle"
                        color="red"
                        onClick={() =>
                          setSelectedCubeIds((prev) =>
                            prev.filter((x) => x !== id)
                          )
                        }
                      >
                        <IconX size={12} />
                      </ActionIcon>
                    </Group>
                  ) : null;
                })}
              </Stack>
              <Select
                placeholder={t("admin.addCube")}
                data={
                  allCubes
                    ?.filter((c) => !selectedCubeIds.includes(c.id))
                    .map((c) => ({ value: c.id, label: c.name })) ?? []
                }
                searchable
                value={null}
                onChange={(v) => {
                  if (v) setSelectedCubeIds((prev) => [...prev, v]);
                }}
              />
            </div>
          )}
          <Button
            onClick={createTournament}
            loading={loading}
            disabled={(casual && !casualCubeId) || !chosenArea}
          >
            {t("common.create")}
          </Button>
        </Stack>
      </Modal>

      {/* Test Tournament Modal */}
      <Modal
        opened={testOpen}
        onClose={() => setTestOpen(false)}
        title={t("admin.createTestTournament")}
      >
        <Stack>
          <TextInput
            label={t("common.name")}
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={MAX_TOURNAMENT_NAME}
            placeholder="Test Tournament"
          />
          <NumberInput
            label={t("common.players")}
            value={numPlayers}
            onChange={(v) => setNumPlayers(Number(v))}
            min={2}
            max={500}
          />
          <NumberInput
            label={t("common.cubes")}
            value={numCubes}
            onChange={(v) => setNumCubes(Number(v))}
            min={1}
            max={200}
          />
          <NumberInput
            label={t("admin.seed")}
            value={seed}
            onChange={(v) => setSeed(v ? Number(v) : undefined)}
          />
          <Button onClick={createTestTournament} loading={loading}>
            {t("common.create")}
          </Button>
        </Stack>
      </Modal>
    </Container>
  );
}
