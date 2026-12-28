export const AVATAR_OUTPUT_SIZE = 512;
export const AVATAR_MAX_UPLOAD_BYTES = 5 * 1024 * 1024; // 5MB

export interface CropState {
  zoom: number;
  offsetX: number;
  offsetY: number;
}

function canvasToBlob(
  canvas: HTMLCanvasElement,
  mimeType: string,
  quality: number,
): Promise<Blob | null> {
  return new Promise((resolve) => {
    canvas.toBlob((blob) => resolve(blob), mimeType, quality);
  });
}

export function loadImageFromFile(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = (err) => {
      URL.revokeObjectURL(url);
      reject(err);
    };
    img.src = url;
  });
}

/**
 * Render the cropped square region onto a 512x512 canvas and encode as WebP
 * (with automatic JPEG fallback) under AVATAR_MAX_UPLOAD_BYTES.
 */
export async function cropImageToAvatarFile(
  image: HTMLImageElement,
  crop: CropState,
  viewportSize: number,
  maxBytes: number = AVATAR_MAX_UPLOAD_BYTES,
): Promise<File> {
  const canvas = document.createElement("canvas");
  canvas.width = AVATAR_OUTPUT_SIZE;
  canvas.height = AVATAR_OUTPUT_SIZE;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    throw new Error("Unable to initialize 2D canvas context.");
  }

  const naturalW = image.naturalWidth || image.width;
  const naturalH = image.naturalHeight || image.height;
  const baseScale = Math.max(viewportSize / naturalW, viewportSize / naturalH);
  const totalScale = baseScale * Math.max(1, crop.zoom);
  const scaleToOutput = AVATAR_OUTPUT_SIZE / viewportSize;

  const drawW = naturalW * totalScale * scaleToOutput;
  const drawH = naturalH * totalScale * scaleToOutput;
  const drawX =
    (AVATAR_OUTPUT_SIZE - drawW) / 2 + crop.offsetX * scaleToOutput;
  const drawY =
    (AVATAR_OUTPUT_SIZE - drawH) / 2 + crop.offsetY * scaleToOutput;

  ctx.clearRect(0, 0, AVATAR_OUTPUT_SIZE, AVATAR_OUTPUT_SIZE);
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(image, drawX, drawY, drawW, drawH);

  const qualitySteps = [0.92, 0.8, 0.65, 0.5];

  // Prefer WebP; fall back to JPEG if WebP encoding is unsupported or oversized.
  for (const mimeType of ["image/webp", "image/jpeg"] as const) {
    for (const quality of qualitySteps) {
      const blob = await canvasToBlob(canvas, mimeType, quality);
      if (blob && blob.type === mimeType && blob.size <= maxBytes) {
        const ext = mimeType === "image/webp" ? "webp" : "jpg";
        return new File([blob], `avatar.${ext}`, { type: mimeType });
      }
    }
  }

  throw new Error("Cropped avatar exceeds the 5MB upload size limit.");
}
