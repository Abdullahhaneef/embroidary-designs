"use client";

import { useEffect, useMemo, useState } from "react";
import { StitchPreview } from "@/components/StitchPreview";
import {
  bundleUrl,
  createJob,
  designUrl,
  dstUrl,
  getJob,
  getPreview,
  pesUrl,
  type JobStatusResponse,
  type PreviewPayload,
} from "@/lib/api";

type Step = "compose" | "processing" | "ready";

const FABRICS = [
  { value: "twill", label: "Twill (default)" },
  { value: "cotton", label: "Cotton" },
  { value: "polyester", label: "Polyester" },
  { value: "denim", label: "Denim" },
  { value: "fleece", label: "Fleece" },
  { value: "performance", label: "Performance" },
];

export default function HomePage() {
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [widthIn, setWidthIn] = useState(3);
  const [fabric, setFabric] = useState("twill");
  const [mode, setMode] = useState<"patch" | "direct">("patch");
  const [step, setStep] = useState<Step>("compose");
  const [job, setJob] = useState<JobStatusResponse | null>(null);
  const [preview, setPreview] = useState<PreviewPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const fileLabel = useMemo(() => file?.name ?? "Drop logo / artwork", [file]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  useEffect(() => {
    if (step !== "processing" || !job?.job_id) return;
    let cancelled = false;

    const poll = async () => {
      try {
        const status = await getJob(job.job_id);
        if (cancelled) return;
        setJob(status);
        if (status.status === "completed") {
          const p = await getPreview(status.job_id);
          if (cancelled) return;
          setPreview(p);
          setStep("ready");
          setBusy(false);
          return;
        }
        if (status.status === "failed") {
          setError(status.error || status.message || "Processing failed");
          setStep("compose");
          setBusy(false);
          return;
        }
        window.setTimeout(poll, 700);
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Polling failed");
        setStep("compose");
        setBusy(false);
      }
    };

    poll();
    return () => {
      cancelled = true;
    };
  }, [step, job?.job_id]);

  function onFile(next: File | null) {
    setError(null);
    setPreview(null);
    setJob(null);
    setStep("compose");
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setFile(next);
    setPreviewUrl(next ? URL.createObjectURL(next) : null);
  }

  async function onGenerate() {
    if (!file) {
      setError("Upload artwork first.");
      return;
    }
    setBusy(true);
    setError(null);
    setPreview(null);
    try {
      const created = await createJob(file, {
        width_in: widthIn,
        fabric,
        mode,
      });
      setJob({
        job_id: created.job_id,
        status: "uploaded",
        progress: 0.05,
        message: "Uploaded",
      });
      setStep("processing");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
      setBusy(false);
    }
  }

  return (
    <main className="relative mx-auto flex min-h-screen w-full max-w-6xl flex-col px-5 pb-16 pt-8 sm:px-8">
      <header className="mb-10 flex items-end justify-between gap-6">
        <div>
          <p className="mb-2 text-xs tracking-[0.28em] text-[var(--gold)] uppercase">
            Barudan-ready DST
          </p>
          <h1
            className="text-5xl leading-none tracking-tight text-[var(--fog)] sm:text-6xl"
            style={{ fontFamily: "var(--font-display), serif" }}
          >
            Stitchwright
          </h1>
          <p className="mt-3 max-w-md text-sm leading-relaxed text-[var(--mist)]">
            Artwork in. Production stitches out. AI assists structure; embroidery
            rules drive density, underlay, and pathing.
          </p>
        </div>
        <div className="hidden text-right text-xs text-[var(--mist)] sm:block">
          <div>MVP · Twill patches</div>
          <div className="mt-1 text-[var(--gold)]">Satin · Tatami · DST</div>
        </div>
      </header>

      <section className="grid flex-1 gap-8 lg:grid-cols-[1.05fr_0.95fr]">
        <div className="flex flex-col gap-5">
          <label
            className="group relative flex min-h-[280px] cursor-pointer flex-col items-center justify-center overflow-hidden border border-[var(--line)] bg-[var(--panel)] px-6 py-10 transition duration-500 hover:border-[rgba(198,161,91,0.45)]"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              const dropped = e.dataTransfer.files?.[0];
              if (dropped) onFile(dropped);
            }}
          >
            {previewUrl ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={previewUrl}
                alt="Artwork preview"
                className="max-h-[240px] max-w-full object-contain opacity-95 transition duration-700 group-hover:scale-[1.02]"
              />
            ) : (
              <div className="text-center">
                <div
                  className="mb-3 text-3xl text-[var(--fog)]"
                  style={{ fontFamily: "var(--font-display), serif" }}
                >
                  Place your mark
                </div>
                <p className="text-sm text-[var(--mist)]">PNG, JPG, or WEBP</p>
              </div>
            )}
            <input
              type="file"
              accept=".png,.jpg,.jpeg,.webp,.svg"
              className="absolute inset-0 cursor-pointer opacity-0"
              onChange={(e) => onFile(e.target.files?.[0] ?? null)}
            />
            <span className="pointer-events-none absolute bottom-4 left-4 text-xs tracking-wide text-[var(--mist)]">
              {fileLabel}
            </span>
          </label>

          <div className="grid gap-4 border border-[var(--line)] bg-[var(--panel)] p-5 sm:grid-cols-3">
            <label className="flex flex-col gap-2 text-xs tracking-wide text-[var(--mist)]">
              Size (inches)
              <input
                type="number"
                min={0.5}
                max={12}
                step={0.1}
                value={widthIn}
                onChange={(e) => setWidthIn(Number(e.target.value))}
                className="border border-[var(--line)] bg-[#0f1c21] px-3 py-2 text-sm text-[var(--fog)] outline-none focus:border-[var(--gold)]"
              />
            </label>
            <label className="flex flex-col gap-2 text-xs tracking-wide text-[var(--mist)]">
              Fabric
              <select
                value={fabric}
                onChange={(e) => setFabric(e.target.value)}
                className="border border-[var(--line)] bg-[#0f1c21] px-3 py-2 text-sm text-[var(--fog)] outline-none focus:border-[var(--gold)]"
              >
                {FABRICS.map((f) => (
                  <option key={f.value} value={f.value}>
                    {f.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-2 text-xs tracking-wide text-[var(--mist)]">
              Mode
              <select
                value={mode}
                onChange={(e) => setMode(e.target.value as "patch" | "direct")}
                className="border border-[var(--line)] bg-[#0f1c21] px-3 py-2 text-sm text-[var(--fog)] outline-none focus:border-[var(--gold)]"
              >
                <option value="patch">Patch</option>
                <option value="direct">Direct embroidery</option>
              </select>
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={busy}
              onClick={onGenerate}
              className="bg-[var(--thread)] px-6 py-3 text-sm font-medium tracking-wide text-[#fff7f2] transition hover:bg-[var(--thread-deep)] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {busy ? "Digitizing…" : "Generate DST"}
            </button>
            {job?.job_id && step === "ready" && (
              <>
                <a
                  href={bundleUrl(job.job_id)}
                  className="border border-[var(--gold)] bg-[var(--gold)] px-5 py-3 text-sm font-medium tracking-wide text-[#1a1610] transition hover:brightness-110"
                >
                  Download bundle (DST + PES)
                </a>
                <a
                  href={dstUrl(job.job_id)}
                  className="border border-[var(--gold)] px-5 py-3 text-sm tracking-wide text-[var(--gold)] transition hover:bg-[rgba(198,161,91,0.12)]"
                >
                  DST only
                </a>
                <a
                  href={pesUrl(job.job_id)}
                  className="border border-[var(--line)] px-5 py-3 text-sm tracking-wide text-[var(--fog)] transition hover:bg-[rgba(255,255,255,0.04)]"
                  title="Includes thread colours natively — best for online viewers."
                >
                  PES (with colours)
                </a>
                <a
                  href={designUrl(job.job_id)}
                  className="px-3 py-3 text-sm text-[var(--mist)] underline-offset-4 hover:underline"
                >
                  Design JSON
                </a>
              </>
            )}
          </div>

          {error && (
            <p className="border border-[rgba(196,92,62,0.45)] bg-[rgba(196,92,62,0.12)] px-4 py-3 text-sm text-[#f0c2b4]">
              {error}
            </p>
          )}
        </div>

        <aside className="flex flex-col border border-[var(--line)] bg-[var(--panel)]">
          <div className="flex items-center justify-between border-b border-[var(--line)] px-5 py-4">
            <div>
              <div
                className="text-xl text-[var(--fog)]"
                style={{ fontFamily: "var(--font-display), serif" }}
              >
                Stitch preview
              </div>
              <p className="mt-1 text-xs text-[var(--mist)]">
                {step === "ready" && preview
                  ? `${preview.region_count} regions · ${preview.stitch_count} stitches`
                  : step === "processing"
                    ? job?.message || "Working…"
                    : "Waiting for artwork"}
              </p>
            </div>
            {job && (
              <div className="text-right text-xs text-[var(--gold)]">
                {(job.progress * 100).toFixed(0)}%
                <div className="mt-1 text-[var(--mist)]">{job.status}</div>
              </div>
            )}
          </div>

          <div className="relative flex-1 p-3">
            {preview ? (
              <StitchPreview preview={preview} />
            ) : (
              <div className="flex h-[min(58vh,520px)] items-center justify-center bg-[#0c181c]">
                <div className="max-w-[16rem] text-center">
                  <div
                    className="mb-2 text-2xl text-[var(--fog)]"
                    style={{ fontFamily: "var(--font-display), serif" }}
                  >
                    {step === "processing" ? "Threading the path" : "No stitches yet"}
                  </div>
                  <p className="text-sm text-[var(--mist)]">
                    {step === "processing"
                      ? "Cleaning, segmenting, and applying embroidery rules."
                      : "Upload a logo and generate to see the simulated stitch paths."}
                  </p>
                  {step === "processing" && (
                    <div className="mx-auto mt-6 h-1 w-40 overflow-hidden bg-[rgba(231,238,240,0.12)]">
                      <div
                        className="h-full bg-[var(--gold)] transition-all duration-500"
                        style={{ width: `${Math.max(8, (job?.progress ?? 0) * 100)}%` }}
                      />
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>

          {preview && (
            <div className="flex flex-wrap gap-2 border-t border-[var(--line)] px-5 py-4">
              {preview.color_stops.map((c) => (
                <span
                  key={c}
                  className="inline-flex items-center gap-2 text-xs text-[var(--mist)]"
                >
                  <span
                    className="inline-block h-3 w-3 border border-[var(--line)]"
                    style={{ background: c }}
                  />
                  {c}
                </span>
              ))}
            </div>
          )}
        </aside>
      </section>
    </main>
  );
}
