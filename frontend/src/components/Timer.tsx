import { useState, useEffect } from "react";
import { Text, Paper } from "@mantine/core";
import { IconClock, IconPlayerPause } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";
import { formatClock, remainingSeconds } from "../utils/timer";

export function Timer({ endsAt, pausedRemaining = null }: { endsAt: string | null; pausedRemaining?: number | null }) {
  const { t } = useTranslation();
  const [now, setNow] = useState(() => Date.now());
  const paused = pausedRemaining !== null;

  useEffect(() => {
    // A paused timer stands still; only a running one needs the clock.
    if (paused || !endsAt) return;
    setNow(Date.now());
    const interval = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(interval);
  }, [endsAt, paused]);

  const remaining = remainingSeconds(endsAt, pausedRemaining, now);
  if (remaining === null) return null;

  const isWarning = remaining <= 300 && remaining > 0;
  const isExpired = remaining <= 0;
  const color = paused ? "gray" : isExpired ? "red" : isWarning ? "orange" : "blue";
  const Icon = paused ? IconPlayerPause : IconClock;

  return (
    <Paper p="sm" radius="md" bg={`var(--mantine-color-${color}-light)`} mb="md">
      <Text ta="center" fw={700} size="xl" c={color}>
        <Icon size={20} style={{ verticalAlign: "middle", marginRight: 8 }} />
        {formatClock(remaining)}
      </Text>
      {paused && (
        <Text ta="center" size="sm" fw={600} c={color}>{t("timer.paused")}</Text>
      )}
    </Paper>
  );
}
