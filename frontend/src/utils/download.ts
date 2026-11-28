import { apiFetchBlob } from "../api/client";

/** Downloads `path` from the API and saves it as `filename`. Rejects like apiFetch. */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const blob = await apiFetchBlob(path);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  // Append to the DOM and defer revoke — some browsers (Safari/Firefox) won't
  // start the download for a detached anchor or if the blob URL is revoked
  // synchronously right after click().
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
