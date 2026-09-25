import { api } from "./api";

/**
 * Pull a file from the API and hand it to the browser.
 *
 * The API is behind a session cookie, so a plain <a href> would work but gives
 * no way to report a failure; this surfaces one instead of downloading a page
 * of JSON error.
 */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const res = await api.raw(path);
  if (!res.ok) throw new Error("That export could not be produced");
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
