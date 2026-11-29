import { Modal, Stack, Group, ActionIcon, Button, Center, Loader, Text } from "@mantine/core";
import { IconDownload, IconZoomIn, IconZoomOut, IconZoomReset } from "@tabler/icons-react";
import { TransformWrapper, TransformComponent } from "react-zoom-pan-pinch";
import { useTranslation } from "react-i18next";
import { ImageFailed, useImageStatus } from "./LazyImage";

interface Props {
  src: string | null;
  onClose: () => void;
  /** Shown under the photo, e.g. where it was taken. */
  caption?: string;
}

export function PhotoViewer({ src, onClose, caption }: Props) {
  const { t } = useTranslation();
  const photo = useImageStatus(src);
  return (
    <Modal opened={src !== null} onClose={onClose}
      fullScreen padding={0} withCloseButton
      styles={{ close: { position: "absolute", top: 12, right: 12, zIndex: 10 }, body: { height: "100%", display: "flex", flexDirection: "column" } }}>
      {src && (
        <TransformWrapper minScale={1} maxScale={5} doubleClick={{ mode: "toggle", step: 2 }} pinch={{ step: 5 }}>
          {({ zoomIn, zoomOut, resetTransform }) => (
            <Stack gap={0} h="100%">
              <div style={{ flex: 1, overflow: "hidden", position: "relative" }}>
                <TransformComponent wrapperStyle={{ width: "100%", height: "100%" }}
                  contentStyle={{ width: "100%", height: "100%", display: "flex", alignItems: "center", justifyContent: "center" }}>
                  <img src={src} alt="" ref={photo.ref} onLoad={photo.onLoad} onError={photo.onError}
                    style={{ maxWidth: "100%", maxHeight: "100%", objectFit: "contain", visibility: photo.status === "loaded" ? "visible" : "hidden" }} />
                </TransformComponent>
                {photo.status !== "loaded" && (
                  <Center style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
                    {photo.status === "loading" ? <Loader /> : <ImageFailed />}
                  </Center>
                )}
              </div>
              {caption && (
                <Text size="sm" ta="center" px="sm" pt="sm" style={{ overflowWrap: "anywhere" }}>
                  {caption}
                </Text>
              )}
              <Group justify="center" gap="xs" p="sm">
                <ActionIcon variant="light" size="lg" onClick={() => zoomOut()}><IconZoomOut size={18} /></ActionIcon>
                <ActionIcon variant="light" size="lg" onClick={() => resetTransform()}><IconZoomReset size={18} /></ActionIcon>
                <ActionIcon variant="light" size="lg" onClick={() => zoomIn()}><IconZoomIn size={18} /></ActionIcon>
                <Button size="sm" variant="light" leftSection={<IconDownload size={16} />}
                  component="a" href={src} download>
                  {t("common.download")}
                </Button>
              </Group>
            </Stack>
          )}
        </TransformWrapper>
      )}
    </Modal>
  );
}
