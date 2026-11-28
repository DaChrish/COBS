/**
 * Props for <Trans> when `values` hold user input (usernames, cube names).
 *
 * The project interpolates with `escapeValue: false`, so <Trans> would parse a
 * value like "<img ...>" as markup and drop it. Escaping the values first makes
 * them plain text for the parser; `shouldUnescape` turns the entities back into
 * the original characters, rendered by React as text. Markup in the
 * translation itself (<strong>, <b>) still works via `components`.
 */
export const TRANS_PLAIN_VALUES = {
  tOptions: { interpolation: { escapeValue: true } },
  shouldUnescape: true,
} as const;
