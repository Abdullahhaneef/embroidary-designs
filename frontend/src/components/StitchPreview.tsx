"use client";

import { useEffect, useRef } from "react";
import type { PreviewPayload } from "@/lib/api";

type Props = {
  preview: PreviewPayload;
};

export function StitchPreview({ preview }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    const cssW = canvas.clientWidth;
    const cssH = canvas.clientHeight;
    canvas.width = Math.floor(cssW * dpr);
    canvas.height = Math.floor(cssH * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    ctx.clearRect(0, 0, cssW, cssH);
    ctx.fillStyle = "#0c181c";
    ctx.fillRect(0, 0, cssW, cssH);

    const pad = 28;
    const scale = Math.min(
      (cssW - pad * 2) / Math.max(preview.width_mm, 1),
      (cssH - pad * 2) / Math.max(preview.height_mm, 1),
    );
    const ox = (cssW - preview.width_mm * scale) / 2;
    const oy = (cssH - preview.height_mm * scale) / 2;

    // Hoop / patch outline
    ctx.strokeStyle = "rgba(231,238,240,0.22)";
    ctx.lineWidth = 1;
    ctx.strokeRect(ox, oy, preview.width_mm * scale, preview.height_mm * scale);

    for (const path of preview.paths) {
      if (!path.points.length) continue;
      ctx.beginPath();
      path.points.forEach(([x, y], i) => {
        const px = ox + x * scale;
        const py = oy + y * scale;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.strokeStyle = path.color || "#c6a15b";
      ctx.lineWidth = 1.1;
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.stroke();
    }
  }, [preview]);

  return (
    <canvas
      ref={canvasRef}
      className="h-[min(58vh,520px)] w-full rounded-sm"
      aria-label="Stitch preview"
    />
  );
}
