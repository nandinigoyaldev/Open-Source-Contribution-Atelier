import React, { useEffect, useRef, useState } from "react";
import { ZoomIn, ZoomOut, X } from "lucide-react";
import {
  cropImageToAvatarFile,
  loadImageFromFile,
} from "../../lib/avatarCrop";

const VIEWPORT_SIZE = 280;

interface AvatarCropModalProps {
  file: File;
  onConfirm: (croppedFile: File) => void;
  onCancel: () => void;
}

export function AvatarCropModal({
  file,
  onConfirm,
  onCancel,
}: AvatarCropModalProps) {
  const [imageEl, setImageEl] = useState<HTMLImageElement | null>(null);
  const [previewSrc, setPreviewSrc] = useState<string>("");
  const [zoom, setZoom] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [isProcessing, setIsProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dragRef = useRef<{
    active: boolean;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
  }>({ active: false, startX: 0, startY: 0, originX: 0, originY: 0 });

  useEffect(() => {
    let active = true;
    const objectUrl = URL.createObjectURL(file);
    setPreviewSrc(objectUrl);

    loadImageFromFile(file)
      .then((img) => {
        if (active) {
          setImageEl(img);
          setZoom(1);
          setOffset({ x: 0, y: 0 });
          setError(null);
        }
      })
      .catch(() => {
        if (active) {
          setError("Could not load selected image.");
        }
      });

    return () => {
      active = false;
      URL.revokeObjectURL(objectUrl);
    };
  }, [file]);

  const clampOffset = (x: number, y: number, currentZoom: number) => {
    if (!imageEl) return { x, y };
    const natW = imageEl.naturalWidth || imageEl.width;
    const natH = imageEl.naturalHeight || imageEl.height;
    const baseScale = Math.max(VIEWPORT_SIZE / natW, VIEWPORT_SIZE / natH);
    const scaledW = natW * baseScale * currentZoom;
    const scaledH = natH * baseScale * currentZoom;
    const maxX = Math.max(0, (scaledW - VIEWPORT_SIZE) / 2);
    const maxY = Math.max(0, (scaledH - VIEWPORT_SIZE) / 2);
    return {
      x: Math.min(maxX, Math.max(-maxX, x)),
      y: Math.min(maxY, Math.max(-maxY, y)),
    };
  };

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      originX: offset.x,
      originY: offset.y,
    };
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragRef.current.active) return;
    const dx = e.clientX - dragRef.current.startX;
    const dy = e.clientY - dragRef.current.startY;
    setOffset(
      clampOffset(
        dragRef.current.originX + dx,
        dragRef.current.originY + dy,
        zoom,
      ),
    );
  };

  const handlePointerUp = () => {
    dragRef.current.active = false;
  };

  const handleZoomChange = (nextZoom: number) => {
    const clamped = Math.min(3, Math.max(1, nextZoom));
    setZoom(clamped);
    setOffset((prev) => clampOffset(prev.x, prev.y, clamped));
  };

  const handleApply = async () => {
    if (!imageEl) return;
    setIsProcessing(true);
    setError(null);
    try {
      const croppedFile = await cropImageToAvatarFile(
        imageEl,
        { zoom, offsetX: offset.x, offsetY: offset.y },
        VIEWPORT_SIZE,
      );
      onConfirm(croppedFile);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to crop avatar image.",
      );
    } finally {
      setIsProcessing(false);
    }
  };

  const baseScale = imageEl
    ? Math.max(
        VIEWPORT_SIZE / (imageEl.naturalWidth || imageEl.width),
        VIEWPORT_SIZE / (imageEl.naturalHeight || imageEl.height),
      )
    : 1;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Crop avatar"
    >
      <div className="w-full max-w-sm rounded-2xl border-2 border-black bg-white p-5 shadow-xl dark:bg-[#1f1c18] dark:border-[#3d362e] space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold uppercase tracking-wide text-text dark:text-[#f0ebe2]">
            Crop Avatar (512×512)
          </h3>
          <button
            type="button"
            onClick={onCancel}
            aria-label="Cancel crop"
            className="rounded-lg p-1 text-muted hover:bg-black/5 dark:hover:bg-white/10"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex justify-center">
          <div
            className="relative overflow-hidden rounded-xl border-2 border-black bg-black/10 cursor-grab active:cursor-grabbing select-none touch-none"
            style={{ width: VIEWPORT_SIZE, height: VIEWPORT_SIZE }}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerUp}
            onWheel={(e) => {
              e.preventDefault();
              handleZoomChange(zoom + (e.deltaY < 0 ? 0.1 : -0.1));
            }}
          >
            {previewSrc && (
              <img
                src={previewSrc}
                alt="Crop preview"
                draggable={false}
                className="pointer-events-none max-w-none origin-center"
                style={{
                  position: "absolute",
                  left: "50%",
                  top: "50%",
                  width: imageEl
                    ? (imageEl.naturalWidth || imageEl.width) * baseScale
                    : VIEWPORT_SIZE,
                  height: imageEl
                    ? (imageEl.naturalHeight || imageEl.height) * baseScale
                    : VIEWPORT_SIZE,
                  transform: `translate(-50%, -50%) translate(${offset.x}px, ${offset.y}px) scale(${zoom})`,
                }}
              />
            )}
          </div>
        </div>

        <div className="flex items-center gap-3">
          <ZoomOut className="h-4 w-4 text-muted flex-shrink-0" />
          <input
            type="range"
            min={1}
            max={3}
            step={0.05}
            value={zoom}
            aria-label="Zoom"
            onChange={(e) => handleZoomChange(parseFloat(e.target.value))}
            className="w-full accent-primary"
          />
          <ZoomIn className="h-4 w-4 text-muted flex-shrink-0" />
        </div>

        {error && (
          <p className="text-xs font-medium text-red-600 dark:text-red-400">
            {error}
          </p>
        )}

        <div className="flex justify-end gap-2 pt-1">
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg border-2 border-black/20 px-4 py-1.5 text-xs font-bold hover:bg-black/5 dark:border-[#3d362e] dark:text-[#f0ebe2]"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleApply}
            disabled={!imageEl || isProcessing}
            className="rounded-lg border-2 border-black bg-accent px-4 py-1.5 text-xs font-bold text-black hover:opacity-90 disabled:opacity-50"
          >
            {isProcessing ? "Cropping..." : "Apply Crop"}
          </button>
        </div>
      </div>
    </div>
  );
}
