/**
 * Triggers a browser download for a Blob returned by the API (receipts, CSV exports).
 */
export function saveBlobAs(blob: Blob, fileName: string): void {
  const blobUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = blobUrl;
  anchor.download = fileName;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(blobUrl);
}

/**
 * Starts a browser download from a URL that already answers with `Content-Disposition:
 * attachment` (S3 presigned transcript links), so the page itself never navigates away.
 */
export function startUrlDownload(url: string): void {
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}
