"use client";

import { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { DemoHero } from "@/components/demo/DemoHero";
import { AnalysisPreview } from "@/components/demo/AnalysisPreview";
import { DemoSettings } from "@/components/demo/DemoSettings";
import { DemoCallStage } from "@/components/demo/DemoCallStage";
import { DemoEndScreen } from "@/components/demo/DemoEndScreen";
import { PreCallCheck } from "@/components/demo/PreCallCheck";
import { WebsiteAnalyzerForm } from "@/components/demo/WebsiteAnalyzerForm";
import { PublicFooter } from "@/components/public/PublicFooter";
import { PublicHeader } from "@/components/public/PublicHeader";
import { useLeadModal } from "@/context/lead-modal-context";
import { useDemoSession } from "@/hooks/useDemoSession";
import { useLiveKitDemo } from "@/hooks/useLiveKitDemo";
import { api } from "@/lib/api";
import {
  DEFAULT_DEMO_SETTINGS,
  type DemoAnalysis,
  type DemoSettings as DemoSettingsType,
} from "@/lib/demo-types";

type Step = "input" | "analyzing" | "review" | "precheck" | "call" | "ended";

const STEP_LABELS = ["Website", "Settings", "Live demo"];
const STEP_INDEX: Record<Step, number> = {
  input: 0,
  analyzing: 0,
  review: 1,
  precheck: 2,
  call: 2,
  ended: 2,
};

function StepRail({ active }: { active: number }) {
  return (
    <ol className="mb-6 flex flex-wrap items-center gap-2 font-mono text-[10px] uppercase tracking-wider">
      {STEP_LABELS.map((label, index) => {
        const state = index === active ? "current" : index < active ? "done" : "upcoming";
        return (
          <li key={label} className="flex items-center gap-2">
            <span
              aria-current={state === "current" ? "step" : undefined}
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 ${
                state === "current"
                  ? "border-[var(--ink-primary)] bg-[var(--ink-primary)] text-[var(--surface-panel)]"
                  : state === "done"
                    ? "border-[var(--accent-signal)] text-[var(--accent-signal)]"
                    : "border-[var(--border-hairline)] text-[var(--ink-muted)]"
              }`}
            >
              <span aria-hidden="true">{index + 1}</span>
              {label}
            </span>
            {index < STEP_LABELS.length - 1 ? (
              <span aria-hidden="true" className="text-[var(--ink-muted)]">
                /
              </span>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}

export default function DemoPage() {
  const { openLeadModal } = useLeadModal();
  const demoSession = useDemoSession();
  const livekit = useLiveKitDemo();

  const [step, setStep] = useState<Step>("input");
  const [url, setUrl] = useState("");
  const [analysis, setAnalysis] = useState<DemoAnalysis | null>(null);
  const [settings, setSettings] = useState<DemoSettingsType>(DEFAULT_DEMO_SETTINGS);
  const [maxSeconds, setMaxSeconds] = useState(900);
  const [accessMode, setAccessMode] = useState("captcha");
  const [enabled, setEnabled] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const userEndedRef = useRef(false);

  useEffect(() => {
    let alive = true;
    api
      .getPublicDemoConfig()
      .then((config) => {
        if (!alive) return;
        setEnabled(config.enabled);
        setAccessMode(config.access_mode || "captcha");
        if (config.max_seconds) setMaxSeconds(config.max_seconds);
      })
      .catch(() => {
        // Config is best-effort; the analyze endpoint reports real errors.
      });
    return () => {
      alive = false;
    };
  }, []);

  const { disconnect } = livekit;
  const endSession = demoSession.end;

  // When the server clock (or the agent) ends the session, leave the room and show the summary.
  useEffect(() => {
    if (step !== "call") return;
    if (demoSession.status === "ended") {
      void disconnect();
      setStep("ended");
    }
  }, [demoSession.status, step, disconnect]);

  // Keep the live stage at the top of the screen - transcript and controls must be visible.
  useEffect(() => {
    if (step === "call" || step === "ended" || step === "precheck") {
      window.scrollTo({ top: 0 });
    }
  }, [step]);

  // If the agent leaves the room first (for example at the hard stop), end the session too.
  useEffect(() => {
    if (step !== "call") return;
    if (livekit.connection !== "disconnected") return;
    if (userEndedRef.current) return;
    void endSession("agent_completed");
  }, [livekit.connection, step, endSession]);

  const handleAnalyze = async (rawUrl: string) => {
    setError(null);
    setUrl(rawUrl);
    setStep("analyzing");
    try {
      const result = await api.analyzeDemoWebsite(rawUrl);
      setAnalysis(result);
      setUrl(result.url);
      setStep("review");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not read that website. Check the URL and try again."
      );
      setStep("input");
    }
  };

  const handleJoin = async ({ email, consent }: { email?: string; consent: boolean }) => {
    if (!analysis) return;
    userEndedRef.current = false;
    const created = await demoSession.start({
      url: analysis.url,
      settings,
      email,
      consent,
    });
    if (!created) return;
    setStep("call");
    await livekit.connect(created);
  };

  const handleEnd = async () => {
    userEndedRef.current = true;
    setStep("ended");
    await livekit.disconnect();
    await demoSession.end("user_ended");
  };

  const handleRestart = () => {
    userEndedRef.current = true;
    void livekit.disconnect();
    demoSession.reset();
    setStep("input");
    setAnalysis(null);
    setUrl("");
    setSettings(DEFAULT_DEMO_SETTINGS);
    setError(null);
  };

  const businessName = analysis?.profile.business_name || "your business";
  const durationSeconds = Math.max(
    0,
    (demoSession.session?.max_seconds ?? maxSeconds) - demoSession.remainingSeconds
  );

  return (
    <div className="flex min-h-screen flex-col bg-[var(--surface-canvas)] text-[var(--ink-primary)]">
      <PublicHeader />
      <main className="flex-1">
        {step === "input" || step === "analyzing" || step === "review" ? <DemoHero /> : null}

        <section className="mx-auto max-w-6xl px-4 py-8 sm:px-6 sm:py-10">
          <StepRail active={STEP_INDEX[step]} />

          {!enabled ? (
            <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-6 text-center">
              <h2 className="text-lg font-bold">The self-serve demo is temporarily unavailable</h2>
              <p className="mx-auto mt-2 max-w-[52ch] text-sm text-[var(--ink-secondary)]">
                We cap demos so every visitor gets a real voice line. Book a walkthrough and we
                will run one for you.
              </p>
              <button
                type="button"
                onClick={() => openLeadModal()}
                className="touch-target mt-4 inline-flex items-center rounded-lg bg-[var(--ink-primary)] px-5 text-sm font-semibold text-[var(--surface-panel)]"
              >
                Book a walkthrough
              </button>
            </div>
          ) : step === "input" ? (
            <div className="mx-auto max-w-2xl rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-5 sm:p-6">
              <WebsiteAnalyzerForm
                initialUrl={url}
                busy={false}
                error={error}
                onAnalyze={handleAnalyze}
              />
            </div>
          ) : step === "analyzing" ? (
            <div
              aria-live="polite"
              className="mx-auto max-w-2xl rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-8 text-center"
            >
              <Loader2
                className="mx-auto h-6 w-6 animate-spin text-[var(--accent-signal)]"
                aria-hidden="true"
              />
              <h2 className="mt-3 text-base font-bold">Reading your website</h2>
              <p className="mt-1 text-sm text-[var(--ink-secondary)]">
                Pulling your services, hours, contact details and FAQs from {url || "your site"}.
              </p>
              <div className="mx-auto mt-6 max-w-md space-y-2">
                {[100, 76, 88].map((width, index) => (
                  <div
                    key={index}
                    className="h-3 animate-pulse rounded bg-[var(--surface-subtle)]"
                    style={{ width: `${width}%` }}
                  />
                ))}
              </div>
              <p className="mt-5 font-mono text-[10px] uppercase tracking-wider text-[var(--ink-muted)]">
                Usually 5-15 seconds
              </p>
            </div>
          ) : step === "review" && analysis ? (
            <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
              <div className="lg:col-span-7">
                <AnalysisPreview
                  analysis={analysis}
                  onReset={() => {
                    setAnalysis(null);
                    setStep("input");
                  }}
                />
              </div>
              <div className="lg:col-span-5">
                <DemoSettings
                  settings={settings}
                  maxSeconds={maxSeconds}
                  onChange={setSettings}
                  onStart={() => setStep("precheck")}
                  onBook={() => openLeadModal()}
                />
              </div>
            </div>
          ) : step === "precheck" ? (
            <PreCallCheck
              accessMode={accessMode}
              maxSeconds={maxSeconds}
              busy={demoSession.status === "starting"}
              error={demoSession.error}
              onJoin={handleJoin}
              onBack={() => setStep("review")}
            />
          ) : step === "call" && demoSession.session ? (
            <DemoCallStage
              session={demoSession.session}
              businessName={businessName}
              connection={livekit.connection}
              error={livekit.error}
              muted={livekit.muted}
              audioBlocked={livekit.audioBlocked}
              micLevel={livekit.micLevel}
              interimText={livekit.interimText}
              agentInterimText={livekit.agentInterimText}
              transcript={livekit.transcript}
              phase={livekit.phase}
              remainingSeconds={demoSession.remainingSeconds}
              maxSeconds={demoSession.session.max_seconds || maxSeconds}
              audioHostRef={livekit.audioHostRef}
              onToggleMute={() => void livekit.toggleMute()}
              onEnableAudio={() => void livekit.enableAudio()}
              onEnd={handleEnd}
            />
          ) : step === "ended" ? (
            <DemoEndScreen
              businessName={businessName}
              endReason={demoSession.endReason || "user_ended"}
              durationSeconds={durationSeconds}
              turnCount={livekit.transcript.length}
              onRestart={handleRestart}
              onBook={() => openLeadModal()}
            />
          ) : null}
        </section>
      </main>
      <PublicFooter />
    </div>
  );
}
