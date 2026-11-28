import { useCallback, useState } from "react";
import { Box, Center, Image, Skeleton, Stack, Text, getRadius, type ElementProps, type ImageProps } from "@mantine/core";
import { IconPhotoOff } from "@tabler/icons-react";
import { useTranslation } from "react-i18next";

export type ImageStatus = "loading" | "loaded" | "failed";

/**
 * Tracks whether the <img> that gets `ref`, `onLoad` and `onError` has loaded.
 * The status belongs to one src: a new src starts at "loading" again.
 * A cached image can finish before React attaches onLoad, so the ref checks
 * `complete` when the element (or its src) is attached.
 */
export function useImageStatus(src: string | null | undefined) {
  const [state, setState] = useState<{ src: typeof src; status: ImageStatus }>({ src, status: "loading" });
  const status: ImageStatus = state.src === src ? state.status : "loading";

  const ref = useCallback(
    (el: HTMLImageElement | null) => {
      if (el && src && el.complete) {
        setState({ src, status: el.naturalWidth > 0 ? "loaded" : "failed" });
      }
    },
    [src]
  );
  const onLoad = useCallback(() => setState({ src, status: "loaded" }), [src]);
  const onError = useCallback(() => setState({ src, status: "failed" }), [src]);

  return { status, ref, onLoad, onError };
}

/** The face shown instead of an image that could not be loaded. */
export function ImageFailed({ compact = false }: { compact?: boolean }) {
  const { t } = useTranslation();
  return (
    <Stack gap={4} align="center" p={4}>
      <IconPhotoOff size={compact ? 20 : 32} color="var(--mantine-color-dimmed)" />
      <Text size={compact ? "xs" : "sm"} c="dimmed" ta="center">
        {t("common.imageFailed")}
      </Text>
    </Stack>
  );
}

type LazyImageProps = ImageProps & ElementProps<"img", keyof ImageProps>;

/**
 * Mantine Image with a Skeleton until the image has loaded and a
 * "could not load" face if it fails. The overlay has the image's size and
 * lets clicks through to the image underneath.
 */
export function LazyImage({ onLoad, onError, ...props }: LazyImageProps) {
  const image = useImageStatus(props.src);
  const radius = getRadius(props.radius);

  return (
    <Box pos="relative" w={props.w ?? "100%"}>
      <Image
        {...props}
        ref={image.ref}
        onLoad={(event) => {
          image.onLoad();
          onLoad?.(event);
        }}
        onError={(event) => {
          image.onError();
          onError?.(event);
        }}
      />
      {image.status !== "loaded" && (
        <div data-image-overlay style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
          {image.status === "loading" ? (
            <Skeleton h="100%" radius={props.radius} />
          ) : (
            <Center h="100%" bg="var(--mantine-color-default-hover)" style={{ borderRadius: radius }}>
              <ImageFailed compact />
            </Center>
          )}
        </div>
      )}
    </Box>
  );
}
