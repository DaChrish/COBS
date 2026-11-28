import { useEffect, useState } from "react";
import { Button, Group, Text } from "@mantine/core";
import { IconClock, IconPlayerPause, IconPlayerPlay } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { apiFetch } from "../../api/client";
import type { Pod } from "../../api/types";
import { describeFailure } from "../../utils/errors";
import { notifyError } from "../../utils/notify";
import { formatClock, remainingSeconds } from "../../utils/timer";

interface Props {
  tournamentId: string;
  pod: Pod;
  /** Reload after a change; the buttons stay locked until it is done. */
  onChanged: () => Promise<unknown> | void;
  /** Opens the dialog that asks before the timer is cleared. */
  onCancel: () => void;
}

/** Minutes the admin can add to or take from a timer, running or paused. */
const ADJUST_STEPS = [-5, -1, 1, 5];

/** "+5" / "−5" (a real minus sign, as on the buttons). */
const stepLabel = (minutes: number) => `${minutes > 0 ? "+" : "−"}${Math.abs(minutes)}`;

/** The pod timer in the admin's drafts tab: the clock and its controls. */
export function PodTimerControls({ tournamentId, pod, onChanged, onCancel }: Props) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const paused = pod.timer_paused_remaining !== null;

  useEffect(() => {
    if (paused || !pod.timer_ends_at) return;
    setNow(Date.now());
    const interval = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(interval);
  }, [pod.timer_ends_at, paused]);

  const run = async (key: string, action: string, body?: object) => {
    setBusy(key);
    try {
      try {
        await apiFetch(`/tournaments/${tournamentId}/pods/${pod.id}/timer/${action}`, {
          method: "POST",
          ...(body ? { body: JSON.stringify(body) } : {}),
        });
      } catch (e) {
        notifyError(describeFailure(e, t("timer.actionFailed"), t));
        return;
      }
      await onChanged();
    } finally {
      setBusy(null);
    }
  };

  const remaining = remainingSeconds(pod.timer_ends_at, pod.timer_paused_remaining, now);
  const color = paused || remaining === null ? "gray" : remaining <= 0 ? "red" : remaining <= 300 ? "orange" : "green";
  const locked = busy !== null;

  return (
    <Group gap="xs" mt="xs" align="center" wrap="wrap">
      <Group gap={4} wrap="nowrap">
        {paused
          ? <IconPlayerPause size={14} style={{ opacity: 0.5 }} />
          : <IconClock size={14} style={{ opacity: 0.5 }} />}
        {remaining !== null && <Text size="xs" fw={600} c={color}>{formatClock(remaining)}</Text>}
        {paused && <Text size="xs" c="dimmed">{t("timer.paused")}</Text>}
      </Group>
      <Group gap={4} wrap="wrap">
        {ADJUST_STEPS.map((minutes) => (
          <Button key={minutes} size="sm" variant="default"
            aria-label={t(minutes > 0 ? "timer.addMinutes" : "timer.subtractMinutes", { count: Math.abs(minutes) })}
            loading={busy === `adjust${minutes}`} disabled={locked}
            onClick={() => run(`adjust${minutes}`, "adjust", { minutes })}>
            {stepLabel(minutes)}
          </Button>
        ))}
        {paused ? (
          <Button size="sm" variant="light" leftSection={<IconPlayerPlay size={14} />}
            loading={busy === "resume"} disabled={locked}
            onClick={() => run("resume", "resume")}>
            {t("timer.resume")}
          </Button>
        ) : (
          <Button size="sm" variant="light" leftSection={<IconPlayerPause size={14} />}
            loading={busy === "pause"} disabled={locked}
            onClick={() => run("pause", "pause")}>
            {t("timer.pause")}
          </Button>
        )}
        <Button size="sm" variant="subtle" color="red" disabled={locked} onClick={onCancel}>
          {t("common.cancel")}
        </Button>
      </Group>
    </Group>
  );
}
