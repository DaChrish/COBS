import { notifications } from "@mantine/notifications";
import i18n from "../i18n";

export function notifyError(message: string): void {
  notifications.show({ color: "red", title: i18n.t("common.error"), message });
}

export function notifySuccess(message: string): void {
  notifications.show({ color: "green", message });
}
