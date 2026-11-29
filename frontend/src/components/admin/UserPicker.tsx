import { useEffect, useMemo, useState } from "react";
import { Select } from "@mantine/core";
import { useDebouncedValue } from "@mantine/hooks";
import { useTranslation } from "react-i18next";
import { apiFetch } from "../../api/client";
import type { UserSummary } from "../../api/types";
import { describeFailure } from "../../utils/errors";
import { notifyError } from "../../utils/notify";

/** Shortest search the server accepts (GET /users?q=). */
const MIN_QUERY = 2;
const SEARCH_PAUSE_MS = 250;

/** "username (Vorname Nachname)"; names left out when empty (or hidden for helpers). */
function optionLabel(u: UserSummary): string {
  const name = [u.first_name, u.last_name].filter(Boolean).join(" ");
  return name ? `${u.username} (${name})` : u.username;
}

/**
 * Finds an account by username or name: after a pause in typing and from two
 * characters on it asks the server. Accounts in `excludeIds` are not offered.
 */
export function UserPicker({
  label,
  excludeIds,
  onPick,
  disabled,
}: {
  label: string;
  excludeIds?: string[];
  /** The picked account, or null once the choice is cleared again (deselect). */
  onPick: (u: UserSummary | null) => void;
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  const [search, setSearch] = useState("");
  const [debounced] = useDebouncedValue(search, SEARCH_PAUSE_MS);
  const [results, setResults] = useState<UserSummary[]>([]);
  const [picked, setPicked] = useState<UserSummary | null>(null);

  const query = debounced.trim();
  useEffect(() => {
    // After a pick the search shows the option's label; that is no new search.
    if (query.length < MIN_QUERY || (picked && debounced === optionLabel(picked))) return;
    let current = true;
    apiFetch<UserSummary[]>(`/users?q=${encodeURIComponent(query)}`)
      .then((users) => {
        if (current) setResults(users);
      })
      .catch((e) => {
        if (current) notifyError(describeFailure(e, t("userPicker.searchFailed"), t));
      });
    return () => {
      current = false;
    };
    // Only a new search starts a request; `picked` is read for the check above.
  }, [query]);

  const options = useMemo(() => {
    const excluded = new Set(excludeIds ?? []);
    const shown = results.filter((u) => !excluded.has(u.id));
    // The picked account stays selectable even when a later search lacks it.
    if (picked && !shown.some((u) => u.id === picked.id)) shown.push(picked);
    return shown;
  }, [results, excludeIds, picked]);

  return (
    <Select
      label={label}
      placeholder={t("userPicker.placeholder")}
      searchable
      disabled={disabled}
      searchValue={search}
      onSearchChange={setSearch}
      // The server already matched username and names; the label may lack the names.
      filter={({ options: all }) => all}
      nothingFoundMessage={query.length >= MIN_QUERY ? t("userPicker.nothingFound") : undefined}
      data={options.map((u) => ({ value: u.id, label: optionLabel(u) }))}
      value={picked?.id ?? null}
      onChange={(id) => {
        const user = options.find((u) => u.id === id) ?? null;
        setPicked(user);
        onPick(user);
      }}
    />
  );
}
