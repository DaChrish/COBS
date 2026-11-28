import { useMediaQuery } from "@mantine/hooks";

/** Phone width; the dialogs of the rescue tools open full screen below it. */
export function useIsMobile(): boolean {
  return useMediaQuery("(max-width: 36em)");
}
