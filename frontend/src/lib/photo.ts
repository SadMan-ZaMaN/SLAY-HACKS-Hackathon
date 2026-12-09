const MAX_SIDE = 3200; // the reader shrinks anything bigger to this anyway

/**
 * Shrinks a phone photo before upload: a 12-megapixel photo becomes about a
 * third of the bytes, so it uploads faster on factory Wi-Fi, and the reader
 * sees exactly what it would have seen. Falls back to the original file if
 * the browser can't decode it (the server then explains what's wrong).
 */
export async function shrinkPhoto(file: File): Promise<Blob> {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
    if (scale === 1) {
      bitmap.close();
      return file;
    }
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d")?.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    return await new Promise((resolve) => canvas.toBlob((blob) => resolve(blob ?? file), "image/jpeg", 0.9));
  } catch {
    return file;
  }
}
