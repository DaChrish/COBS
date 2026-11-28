import { useRef, useState } from "react";
import { Modal, Stack, Text, Group, ActionIcon, Button, Alert } from "@mantine/core";
import { IconPlus, IconMinus, IconAlertCircle } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../api/client";

/** Most games one side can win in a match (best of three). */
const MAX_WINS = 2;

/** A failed report whose message is meant for the player as it is. */
export class ReportError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ReportError";
  }
}

interface Props {
  opened: boolean;
  onClose: () => void;
  opponentName: string;
  /** Sends the report; rejects with the error if it did not go through. */
  onSubmit: (myWins: number, oppWins: number) => Promise<void>;
}

export function MatchReportModal({ opened, onClose, opponentName, onSubmit }: Props) {
  const { t } = useTranslation();
  const [myWins, setMyWins] = useState(0);
  const [oppWins, setOppWins] = useState(0);
  const [confirming, setConfirming] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Guards against a second send before the disabled button re-renders.
  const busy = useRef(false);

  const reset = () => { setMyWins(0); setOppWins(0); setConfirming(false); setError(null); };

  // The page may close the dialog itself (e.g. the match shows up as
  // reported); whatever was entered or shown then belongs to the old match.
  const [wasOpened, setWasOpened] = useState(opened);
  if (opened !== wasOpened) {
    setWasOpened(opened);
    if (opened) reset();
  }

  const handleClose = () => {
    // A report in flight decides itself whether the dialog closes.
    if (busy.current) return;
    reset();
    onClose();
  };

  const submit = async () => {
    if (busy.current) return;
    busy.current = true;
    setSubmitting(true);
    setError(null);
    try {
      await onSubmit(myWins, oppWins);
    } catch (err) {
      setError(
        err instanceof ApiError || err instanceof ReportError ? err.message
          : err instanceof TypeError ? `${t("matchReport.failed")}: ${t("draft.noConnection")}`
          : err instanceof Error && err.message ? `${t("matchReport.failed")}: ${err.message}`
          : t("matchReport.failed")
      );
      return;
    } finally {
      busy.current = false;
      setSubmitting(false);
    }
    handleClose();
  };

  // 0-0 guards against an accidental send; 2-2 cannot happen in a best of three.
  const canSubmit = !(myWins === 0 && oppWins === 0) && !(myWins === MAX_WINS && oppWins === MAX_WINS);

  return (
    <Modal opened={opened} onClose={handleClose} title={t("matchReport.title")} centered>
      {!confirming ? (
        <Stack>
          <Text size="sm" c="dimmed">vs. {opponentName}</Text>
          <Counter label={t("matchReport.myWins")} value={myWins} onChange={setMyWins} />
          <Counter label={t("matchReport.opponentWins")} value={oppWins} onChange={setOppWins} />
          <Button fullWidth onClick={() => setConfirming(true)} disabled={!canSubmit}>
            {t("matchReport.next")}
          </Button>
        </Stack>
      ) : (
        <Stack>
          <Text ta="center" fw={600} size="lg">{myWins} - {oppWins}</Text>
          <Text ta="center" size="sm" c="dimmed">vs. {opponentName}</Text>
          <Text ta="center" size="sm" c="dimmed">{t("matchReport.areYouSure")}</Text>
          {error && (
            <Alert color="red" icon={<IconAlertCircle size={20} />}>{error}</Alert>
          )}
          <Group grow>
            <Button variant="light" disabled={submitting}
              onClick={() => { setError(null); setConfirming(false); }}>
              {t("matchReport.back")}
            </Button>
            <Button color="green" loading={submitting} disabled={!canSubmit} onClick={submit}>
              {t("matchReport.confirm")}
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}

function Counter({ label, value, onChange }: { label: string; value: number; onChange: (v: number) => void }) {
  const { t } = useTranslation();
  return (
    <Group justify="space-between">
      <Text>{label}</Text>
      <Group gap="xs">
        <ActionIcon variant="light" size="xl" aria-label={t("matchReport.decrease", { label })}
          onClick={() => onChange(Math.max(0, value - 1))} disabled={value === 0}>
          <IconMinus size={20} />
        </ActionIcon>
        <Text fw={700} w={30} ta="center" size="lg">{value}</Text>
        <ActionIcon variant="light" size="xl" aria-label={t("matchReport.increase", { label })}
          onClick={() => onChange(Math.min(MAX_WINS, value + 1))} disabled={value >= MAX_WINS}>
          <IconPlus size={20} />
        </ActionIcon>
      </Group>
    </Group>
  );
}
