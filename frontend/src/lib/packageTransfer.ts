/** Reading a package file in, and handing an exported one back out.
 *
 * Shared by the course-package view and the mentor-exercise transfer: both post
 * a zip as base64 inside a JSON body and both save a zip the server streams
 * back, and two copies of the base64 encoder would be two chances to differ on
 * the jsdom fallback below.
 */

/** A file's bytes as base64, without the `data:` prefix.
 *
 * `arrayBuffer()` is the direct route; the `FileReader` branch is the fallback
 * for environments that do not implement it (jsdom, in tests).
 */
export async function fileToBase64(file: File): Promise<string> {
  if (typeof file.arrayBuffer !== 'function') {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result ?? '');
        resolve(result.includes(',') ? result.split(',')[1] : result);
      };
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
  }
  const buffer = await file.arrayBuffer();
  let binary = '';
  const bytes = new Uint8Array(buffer);
  for (let index = 0; index < bytes.byteLength; index += 1) {
    binary += String.fromCharCode(bytes[index]);
  }
  return btoa(binary);
}

/** Save a fetched blob to disk under `filename`. */
export function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
