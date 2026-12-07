"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Room, RoomEvent, Track } from "livekit-client";
import { api } from "@/lib/api";
import {
  Headphones,
  PhoneOutgoing,
  Play,
  Pause,
  Plus,
  Send,
  Volume2,
  VolumeX,
  Globe,
  ListChecks,
  Radio,
  Users,
  ChevronDown,
  ChevronUp,
  Trash2,
  CalendarCheck,
  CalendarDays,
  RefreshCw,
  Ban,
} from "lucide-react";

type PitchContactDraft = {
  phone_number: string;
  recipient_name: string;
  business_name: string;
  industry: string;
  pain_points: string;
  business_tone: string;
  business_address: string;
  business_email: string;
  us_timezone: string;
  scheduled_display?: string;
  website_notes: string;
  extracted_phone: string;
  consented: boolean;
};

type WorkspaceTab = "live_desk" | "intake" | "campaigns" | "calls_leads" | "calendar";

const EMPTY_CONTACT: PitchContactDraft = {
  phone_number: "+15550198888",
  recipient_name: "",
  business_name: "",
  industry: "",
  pain_points: "",
  business_tone: "friendly, consultative",
  business_address: "",
  business_email: "",
  us_timezone: "America/New_York",
  website_notes: "",
  extracted_phone: "",
  consented: true,
};

export default function AdminPitchPage() {
  const [setup, setSetup] = useState<Awaited<ReturnType<typeof api.getAdminPitchSetup>> | null>(null);
  const [pitchStats, setPitchStats] = useState<Awaited<ReturnType<typeof api.getAdminPitchStats>> | null>(null);
  const [campaigns, setCampaigns] = useState<Awaited<ReturnType<typeof api.listAdminPitchCampaigns>>>([]);
  const [callsData, setCallsData] = useState<Awaited<ReturnType<typeof api.listAdminPitchActiveCalls>> | null>(null);
  const [callsAndLeads, setCallsAndLeads] = useState<Awaited<ReturnType<typeof api.listAdminPitchCallsAndLeads>>>([]);

  const [activeTab, setActiveTab] = useState<WorkspaceTab>("live_desk");
  const [showNumberDrawer, setShowNumberDrawer] = useState(false);
  const [sourceFilter, setSourceFilter] = useState<
    "all" | "terminal_sim" | "webrtc_demo" | "production_outbound"
  >("all");
  const [expandedCallId, setExpandedCallId] = useState<string | null>(null);
  const [expandedCampaignId, setExpandedCampaignId] = useState<string | null>(null);
  const [campaignContacts, setCampaignContacts] = useState<
    Record<string, Awaited<ReturnType<typeof api.listAdminPitchCampaignContacts>>>
  >({});
  const [dialMode, setDialMode] = useState<"dummy" | "real">("dummy");
  const [selectedLiveCallId, setSelectedLiveCallId] = useState<string | null>(null);
  const [calendarData, setCalendarData] = useState<Awaited<
    ReturnType<typeof api.getAdminPitchCalendarEvents>
  > | null>(null);
  const [freeSlots, setFreeSlots] = useState<Array<{ start_iso: string; label: string }>>([]);
  const [manualBooking, setManualBooking] = useState({
    customer_name: "",
    business_name: "",
    customer_email: "",
    customer_phone: "+15550198888",
    start_at_local: "",
    duration_minutes: 30,
    notes: "",
  });
  const [bookingBusy, setBookingBusy] = useState(false);

  const [newNumber, setNewNumber] = useState("");
  const [campaignName, setCampaignName] = useState("Veda Voice Outbound Pitch");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [bulkUrlsText, setBulkUrlsText] = useState("");
  const [intakeMode, setIntakeMode] = useState<"single" | "bulk">("single");
  const [extracting, setExtracting] = useState(false);
  const [connectingDemo, setConnectingDemo] = useState(false);

  const [contact, setContact] = useState<PitchContactDraft>(EMPTY_CONTACT);
  const [queuedContacts, setQueuedContacts] = useState<PitchContactDraft[]>([]);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [listeningCallId, setListeningCallId] = useState<string | null>(null);
  const [demoCallId, setDemoCallId] = useState<string | null>(null);
  const [whisperText, setWhisperText] = useState("");
  const roomRef = useRef<Room | null>(null);
  const audioContainerRef = useRef<HTMLDivElement | null>(null);

  const loadAll = useCallback(async () => {
    const labels = [
      "setup",
      "stats",
      "campaigns",
      "active-calls",
      "calls-and-leads",
      "calendar-events",
      "calendar-slots",
    ];
    const results = await Promise.allSettled([
      api.getAdminPitchSetup(),
      api.getAdminPitchStats(),
      api.listAdminPitchCampaigns(),
      api.listAdminPitchActiveCalls(),
      api.listAdminPitchCallsAndLeads(),
      api.getAdminPitchCalendarEvents(),
      api.getAdminPitchFreeSlots(),
    ]);
    const [s, stats, c, calls, cl, cal, slotsRes] = results;
    if (s.status === "fulfilled") setSetup(s.value);
    if (stats.status === "fulfilled") setPitchStats(stats.value);
    if (c.status === "fulfilled") setCampaigns(c.value);
    if (calls.status === "fulfilled") setCallsData(calls.value);
    if (cl.status === "fulfilled") setCallsAndLeads(cl.value);
    if (cal.status === "fulfilled") setCalendarData(cal.value);
    if (slotsRes.status === "fulfilled") setFreeSlots(slotsRes.value.slots);

    const coreErrors = results
      .slice(0, 5)
      .map((r, i) => (r.status === "rejected" ? `${labels[i]}: ${r.reason?.message || "500"}` : null))
      .filter(Boolean);
    if (coreErrors.length > 0) {
      setErrorMsg(coreErrors.join(" | "));
    } else {
      setErrorMsg(null);
    }
  }, []);

  useEffect(() => {
    loadAll();
    const id = setInterval(() => {
      api.listAdminPitchActiveCalls().then(setCallsData).catch(() => {});
    }, 2000);
    return () => clearInterval(id);
  }, [loadAll]);

  useEffect(() => {
    return () => {
      if (roomRef.current) {
        roomRef.current.disconnect();
        roomRef.current = null;
      }
    };
  }, []);

  const stopListening = async () => {
    const endingDemoId = demoCallId;
    if (roomRef.current) {
      await roomRef.current.disconnect();
      roomRef.current = null;
    }
    if (audioContainerRef.current) {
      audioContainerRef.current.innerHTML = "";
    }
    setListeningCallId(null);
    setDemoCallId(null);
    if (endingDemoId) {
      await api.endAdminPitchCall(endingDemoId).catch(() => {});
      await loadAll();
    }
  };

  const handleRegisterNumber = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.registerAdminPitchNumber({ e164: newNumber.trim() });
      setNewNumber("");
      setShowNumberDrawer(false);
      setStatusMsg("Outbound caller ID bound to Veda Voice internal line.");
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not bind phone number.");
    }
  };

  const handleAutofillWebsite = async () => {
    if (!websiteUrl.trim()) {
      setErrorMsg("Enter a prospect website URL to extract details.");
      return;
    }
    setExtracting(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const data = await api.extractAdminPitchWebsite(websiteUrl.trim());
      setContact((prev) => ({
        ...prev,
        phone_number: data.phone_number || "+15550198888",
        recipient_name: data.recipient_name || prev.recipient_name || "Owner",
        business_name: data.business_name || prev.business_name,
        industry: data.industry || prev.industry,
        pain_points: data.pain_points || prev.pain_points,
        business_tone: data.business_tone || prev.business_tone,
        business_address: data.business_address || prev.business_address,
        business_email: data.business_email || prev.business_email,
        us_timezone: data.us_timezone || prev.us_timezone,
        scheduled_display: `${data.scheduled_local_display} / ${data.scheduled_ist_display}`,
        website_notes: data.website_notes || prev.website_notes,
        extracted_phone: data.extracted_phone || "",
      }));
      setStatusMsg(
        `Extracted ${data.business_name} (${data.us_timezone}). Scheduled window: ${data.scheduled_local_display} / ${data.scheduled_ist_display}.`
      );
    } catch (err: any) {
      setErrorMsg(err?.message || "Website extraction failed. Check the URL and retry.");
    } finally {
      setExtracting(false);
    }
  };

  const handleBulkExtractWebsites = async () => {
    const urls = bulkUrlsText
      .split(/[\n,]+/)
      .map((u) => u.trim())
      .filter(Boolean);
    if (urls.length === 0) {
      setErrorMsg("Paste 1 to 100 prospect website URLs, one per line.");
      return;
    }
    setExtracting(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await api.extractAdminPitchBatch(urls);
      const drafts: PitchContactDraft[] = res.items.map((item) => ({
        phone_number: item.phone_number || "+15550198888",
        recipient_name: item.recipient_name || "Owner",
        business_name: item.business_name,
        industry: item.industry,
        pain_points: item.pain_points,
        business_tone: item.business_tone,
        business_address: item.business_address,
        business_email: item.business_email || "",
        us_timezone: item.us_timezone || "America/New_York",
        scheduled_display: `${item.scheduled_local_display} / ${item.scheduled_ist_display}`,
        website_notes: item.website_notes,
        extracted_phone: item.extracted_phone,
        consented: true,
      }));
      setQueuedContacts((prev) => [...prev, ...drafts]);
      setBulkUrlsText("");
      setStatusMsg(
        `Added ${res.succeeded_count} of ${res.total} businesses to batch, scheduled in US prime windows.`
      );
    } catch (err: any) {
      setErrorMsg(err?.message || "Batch extraction failed.");
    } finally {
      setExtracting(false);
    }
  };

  const handleAddProspectToQueue = () => {
    if (!contact.phone_number.trim() || !contact.business_name.trim() || !contact.industry.trim()) {
      setErrorMsg("Phone number, business name, and industry are required.");
      return;
    }
    setErrorMsg(null);
    setQueuedContacts((prev) => [...prev, contact]);
    setContact(EMPTY_CONTACT);
    setStatusMsg("Prospect added to campaign batch.");
  };

  const handleCreateCampaign = async () => {
    setErrorMsg(null);
    setStatusMsg(null);
    const baseContacts =
      queuedContacts.length > 0
        ? queuedContacts
        : contact.phone_number.trim() && contact.business_name.trim() && contact.industry.trim()
          ? [contact]
          : [];

    const contactsToSend = baseContacts.map((c) => ({
      ...c,
      phone_number:
        dialMode === "real" && c.extracted_phone?.trim()
          ? c.extracted_phone.trim()
          : c.phone_number.trim() || "+15550198888",
    }));

    if (contactsToSend.length === 0) {
      setErrorMsg("Add at least one prospect with business name and industry.");
      return;
    }
    try {
      await api.createAdminPitchCampaign({
        name: campaignName.trim() || "Veda Voice Outbound Pitch",
        contacts: contactsToSend,
      });
      setQueuedContacts([]);
      setContact(EMPTY_CONTACT);
      setStatusMsg(`Campaign created with ${contactsToSend.length} prospect(s).`);
      setActiveTab("campaigns");
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to create campaign.");
    }
  };

  const handleStartDemoCall = async () => {
    if (connectingDemo) return;
    if (!contact.business_name.trim() || !contact.industry.trim()) {
      setErrorMsg("Enter Business Name and Industry in Prospect Intake before launching a demo call.");
      setActiveTab("intake");
      return;
    }
    setConnectingDemo(true);
    setErrorMsg(null);
    setStatusMsg(null);
    await stopListening();
    try {
      const res = await api.startAdminPitchDemoCall({
        phone_number: contact.phone_number.trim() || "+15550198888",
        recipient_name: contact.recipient_name.trim() || "Owner",
        business_name: contact.business_name.trim(),
        industry: contact.industry.trim(),
        pain_points: contact.pain_points.trim(),
        business_tone: contact.business_tone.trim(),
        business_address: contact.business_address.trim(),
        business_email: contact.business_email.trim(),
        website_notes: contact.website_notes.trim(),
      });
      const room = new Room();
      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === Track.Kind.Audio && audioContainerRef.current) {
          const el = track.attach() as HTMLAudioElement;
          el.autoplay = true;
          el.controls = true;
          el.className = "w-full h-9";
          audioContainerRef.current.appendChild(el);
          el.play().catch(() => {});
        }
      });
      await room.connect(res.livekit_url, res.token);
      await room.startAudio();
      await room.localParticipant.setMicrophoneEnabled(true);
      roomRef.current = room;
      setDemoCallId(res.call_id);
      setListeningCallId(res.call_id);
      setActiveTab("live_desk");
      setStatusMsg(`Connected to ${res.room_name}. Speak as ${contact.business_name}.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not start browser demo call.");
    } finally {
      setConnectingDemo(false);
    }
  };

  const startListening = async (callId: string) => {
    setErrorMsg(null);
    await stopListening();
    try {
      const tok = await api.getAdminPitchSupervisionToken(callId);
      const room = new Room();
      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === Track.Kind.Audio && audioContainerRef.current) {
          const el = track.attach() as HTMLAudioElement;
          el.autoplay = true;
          el.controls = true;
          el.className = "w-full h-9";
          audioContainerRef.current.appendChild(el);
          el.play().catch(() => {});
        }
      });
      await room.connect(tok.livekit_url, tok.token);
      await room.startAudio();
      roomRef.current = room;
      setListeningCallId(callId);
      setStatusMsg(`Silent monitor active on ${tok.room_name}.`);
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not connect to live call audio.");
    }
  };

  const handleSendWhisper = async (callId: string) => {
    if (!whisperText.trim()) return;
    try {
      await api.whisperAdminPitchCall(callId, whisperText.trim());
      setStatusMsg(`Whisper delivered: "${whisperText.trim()}"`);
      setWhisperText("");
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to send whisper instruction.");
    }
  };

  const handleStartCampaign = async (campaignId: string) => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await api.startAdminPitchCampaign(campaignId);
      const d = res.dispatch_result || {};
      setStatusMsg(
        `Campaign running: ${d.dispatched ?? 0} dispatched, ${d.skipped ?? 0} skipped.`
      );
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to start campaign.");
    }
  };

  const handlePauseCampaign = async (campaignId: string) => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.pauseAdminPitchCampaign(campaignId);
      setStatusMsg("Campaign paused.");
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to pause campaign.");
    }
  };

  const handleToggleCampaignContacts = async (campaignId: string) => {
    if (expandedCampaignId === campaignId) {
      setExpandedCampaignId(null);
      return;
    }
    setExpandedCampaignId(campaignId);
    try {
      const rows = await api.listAdminPitchCampaignContacts(campaignId);
      setCampaignContacts((prev) => ({ ...prev, [campaignId]: rows }));
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not load campaign contacts.");
    }
  };

  const handleDeleteCampaign = async (campaignId: string) => {
    setErrorMsg(null);
    try {
      await api.deleteAdminPitchCampaign(campaignId);
      setStatusMsg("Campaign deleted.");
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not delete campaign.");
    }
  };

  const handleDeleteCall = async (callId: string) => {
    setErrorMsg(null);
    try {
      await api.deleteAdminPitchCall(callId);
      setStatusMsg("Call record deleted.");
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not delete call record.");
    }
  };

  const handleRescheduleContact = async (campaignId: string, contactId: string) => {
    try {
      await api.rescheduleAdminPitchContact(contactId, "disconnected_early");
      const rows = await api.listAdminPitchCampaignContacts(campaignId);
      setCampaignContacts((prev) => ({ ...prev, [campaignId]: rows }));
      setStatusMsg("Contact rescheduled into next US prime window (+1-2 days).");
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not reschedule contact.");
    }
  };

  const handleOptOutContact = async (campaignId: string, contactId: string) => {
    try {
      await api.optOutAdminPitchContact(contactId);
      const rows = await api.listAdminPitchCampaignContacts(campaignId);
      setCampaignContacts((prev) => ({ ...prev, [campaignId]: rows }));
      setStatusMsg("Contact marked opted-out and suppressed.");
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not opt out contact.");
    }
  };

  const handleConnectCalendar = async () => {
    setErrorMsg(null);
    try {
      const res = await api.getAdminPitchCalendarAuthUrl();
      if (res.auth_url) {
        window.location.href = res.auth_url;
      }
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not initiate Google Calendar connection.");
    }
  };

  const handleRunDueCampaigns = async () => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await api.runDueAdminPitchCampaigns();
      setStatusMsg(
        `Checked ${res.campaigns_checked} running campaign(s): ${res.dispatched} dispatched, ${res.skipped} skipped.`
      );
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to run due campaigns.");
    }
  };

  const handleOutcomeChange = async (callId: string, outcome: string) => {
    setErrorMsg(null);
    try {
      await api.updateAdminPitchCallOutcome(callId, outcome);
      setStatusMsg(`Updated call outcome to ${outcome}.`);
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not update call outcome.");
    }
  };

  const handleManualBookingSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualBooking.customer_name.trim() || !manualBooking.customer_email.trim() || !manualBooking.start_at_local) {
      setErrorMsg("Prospect name, email, and date/time are required.");
      return;
    }
    setBookingBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const iso = new Date(manualBooking.start_at_local).toISOString();
      const created = await api.createAdminPitchManualBooking({
        customer_name: manualBooking.customer_name.trim(),
        business_name: manualBooking.business_name.trim(),
        customer_email: manualBooking.customer_email.trim(),
        customer_phone: manualBooking.customer_phone.trim(),
        start_at_iso: iso,
        duration_minutes: manualBooking.duration_minutes,
        notes: manualBooking.notes.trim(),
      });
      setManualBooking({
        customer_name: "",
        business_name: "",
        customer_email: "",
        customer_phone: "+15550198888",
        start_at_local: "",
        duration_minutes: 30,
        notes: "",
      });
      setStatusMsg(
        `Demo booked for ${created.customer_name}. Calendar synced & confirmation email dispatched to ${created.customer_email}.`
      );
      await loadAll();
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not create manual booking.");
    } finally {
      setBookingBusy(false);
    }
  };

  const activeCallsCount = callsData?.active.length ?? 0;
  const filteredLeads = callsAndLeads.filter(
    (item) => sourceFilter === "all" || item.source === sourceFilter
  );

  return (
    <div className="max-w-6xl mx-auto space-y-6 pb-12">
      {/* Header */}
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-[var(--border-hairline)] pb-5">
        <div className="space-y-1 max-w-2xl">
          <h1 className="text-2xl font-semibold tracking-[-0.02em] text-[var(--ink-primary)]">
            Outbound Pitch Desk
          </h1>
          <p className="text-sm text-[var(--ink-secondary)]">
            Internal Veda Voice sales console isolated from client tenants. Extract prospect sites,
            schedule US prime windows, monitor live captions, and review recordings.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleConnectCalendar}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium transition-colors ${
              setup?.calendar_connected
                ? "border-emerald-300 bg-emerald-50/70 text-emerald-900 hover:bg-emerald-100"
                : "border-amber-300 bg-amber-50/70 text-amber-900 hover:bg-amber-100"
            }`}
          >
            <CalendarCheck className="w-3.5 h-3.5" />
            {setup?.calendar_connected ? "Calendar Connected" : "Connect Google Calendar"}
          </button>

          <button
            type="button"
            onClick={() => setShowNumberDrawer((v) => !v)}
            className="inline-flex items-center gap-2 rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-3.5 py-2 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--surface-subtle)] transition-colors"
          >
            <PhoneOutgoing className="w-3.5 h-3.5 text-[var(--accent-signal)]" />
            <span className="tabular-nums">
              {setup?.numbers[0]?.e164 || "Bind Outbound Line"}
            </span>
            {showNumberDrawer ? (
              <ChevronUp className="w-3.5 h-3.5 text-[var(--ink-muted)]" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5 text-[var(--ink-muted)]" />
            )}
          </button>
        </div>
      </header>

      {/* Collapsible Outbound Line Settings */}
      {showNumberDrawer && (
        <section className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-4 flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <h2 className="text-xs font-semibold text-[var(--ink-primary)]">
              Internal Outbound Caller IDs
            </h2>
            <div className="flex flex-wrap gap-1.5">
              {setup?.numbers.length ? (
                setup.numbers.map((n) => (
                  <span
                    key={n.id}
                    className="inline-flex items-center rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-subtle)] px-2.5 py-1 text-xs font-mono tabular-nums text-[var(--ink-primary)]"
                  >
                    {n.e164}
                  </span>
                ))
              ) : (
                <span className="text-xs text-[var(--ink-muted)]">No active number bound.</span>
              )}
            </div>
          </div>
          <form onSubmit={handleRegisterNumber} className="flex items-center gap-2">
            <input
              type="text"
              value={newNumber}
              onChange={(e) => setNewNumber(e.target.value)}
              placeholder="+15551234567"
              className="rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-1.5 text-xs font-mono text-[var(--ink-primary)] w-44"
            />
            <button
              type="submit"
              className="rounded-lg bg-[var(--ink-primary)] px-3.5 py-1.5 text-xs font-medium text-white hover:opacity-90"
            >
              Bind Number
            </button>
          </form>
        </section>
      )}

      {/* Compact Conversion Goal Strip */}
      {pitchStats && (
        <section className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-4 py-3 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-[220px] flex-1">
            <span className="text-xs font-medium text-[var(--ink-primary)] whitespace-nowrap">
              Dec Goal
            </span>
            <div className="h-1.5 flex-1 rounded-full bg-[var(--surface-subtle)] overflow-hidden">
              <div
                className="h-full bg-[var(--accent-signal)] transition-all"
                style={{
                  width: `${Math.min(
                    100,
                    Math.round((pitchStats.demos_booked / pitchStats.december_target) * 100)
                  )}%`,
                }}
              />
            </div>
            <span className="text-xs font-semibold tabular-nums text-[var(--ink-primary)] whitespace-nowrap">
              {pitchStats.demos_booked}/{pitchStats.december_target}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-5 text-xs">
            <span className="text-[var(--ink-muted)]">
              Today <strong className="tabular-nums text-[var(--ink-primary)]">{pitchStats.today_dials}</strong>
            </span>
            <span className="text-[var(--ink-muted)]">
              Connects <strong className="tabular-nums text-[var(--ink-primary)]">{pitchStats.live_connects}</strong>
            </span>
            <span className="text-[var(--ink-muted)]">
              Queued <strong className="tabular-nums text-[var(--ink-primary)]">{pitchStats.queued_leads}</strong>
            </span>
          </div>
        </section>
      )}

      {/* Segregated Workspace Navigation */}
      <nav
        aria-label="Pitch workspace sections"
        className="flex gap-1.5 overflow-x-auto border-b border-[var(--border-hairline)] pb-3"
      >
        <button
          type="button"
          onClick={() => setActiveTab("live_desk")}
          className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors ${
            activeTab === "live_desk"
              ? "bg-[var(--ink-primary)] text-white"
              : "text-[var(--ink-secondary)] hover:bg-[var(--surface-subtle)]"
          }`}
        >
          <Radio className="w-3.5 h-3.5" />
          Live Desk
          {activeCallsCount > 0 && (
            <span className="rounded-full bg-[var(--accent-signal)] px-1.5 py-0.5 text-[10px] font-semibold tabular-nums text-[var(--accent-signal-ink)]">
              {activeCallsCount}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("intake")}
          className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors ${
            activeTab === "intake"
              ? "bg-[var(--ink-primary)] text-white"
              : "text-[var(--ink-secondary)] hover:bg-[var(--surface-subtle)]"
          }`}
        >
          <Globe className="w-3.5 h-3.5" />
          Prospect Intake
          {queuedContacts.length > 0 && (
            <span className="rounded-full bg-[var(--surface-subtle)] px-1.5 py-0.5 text-[10px] font-semibold tabular-nums text-[var(--ink-primary)]">
              {queuedContacts.length}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("campaigns")}
          className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors ${
            activeTab === "campaigns"
              ? "bg-[var(--ink-primary)] text-white"
              : "text-[var(--ink-secondary)] hover:bg-[var(--surface-subtle)]"
          }`}
        >
          <ListChecks className="w-3.5 h-3.5" />
          Campaigns
          <span className="tabular-nums opacity-75">({campaigns.length})</span>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("calls_leads")}
          className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors ${
            activeTab === "calls_leads"
              ? "bg-[var(--ink-primary)] text-white"
              : "text-[var(--ink-secondary)] hover:bg-[var(--surface-subtle)]"
          }`}
        >
          <Users className="w-3.5 h-3.5" />
          Calls &amp; Leads
          <span className="tabular-nums opacity-75">({callsAndLeads.length})</span>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("calendar")}
          className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium transition-colors ${
            activeTab === "calendar"
              ? "bg-[var(--ink-primary)] text-white"
              : "text-[var(--ink-secondary)] hover:bg-[var(--surface-subtle)]"
          }`}
        >
          <CalendarDays className="w-3.5 h-3.5" />
          Calendar
          <span className="tabular-nums opacity-75">
            ({calendarData?.google_events.length ?? 0})
          </span>
        </button>
      </nav>

      {/* Feedback Banners */}
      {statusMsg && (
        <div
          role="status"
          className="rounded-xl border border-emerald-300 bg-emerald-50/70 px-4 py-2.5 text-xs font-medium text-emerald-900"
        >
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div
          role="alert"
          className="rounded-xl border border-rose-300 bg-rose-50/70 px-4 py-2.5 text-xs font-medium text-rose-900"
        >
          {errorMsg}
        </div>
      )}

      {/* TAB 1: LIVE DESK */}
      {activeTab === "live_desk" && (
        <section className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-0.5">
              <h2 className="text-base font-semibold text-[var(--ink-primary)]">
                Live Call Monitor &amp; Whisper
              </h2>
              <p className="text-xs text-[var(--ink-secondary)]">
                Stream real-time captions, listen silently, and send mid-call instructions to Veda.
              </p>
            </div>
            <div className="flex items-center gap-2">
              {listeningCallId && (
                <button
                  type="button"
                  onClick={stopListening}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-rose-700"
                >
                  <VolumeX className="w-3.5 h-3.5" />
                  Disconnect Audio
                </button>
              )}
              <button
                type="button"
                disabled={connectingDemo}
                onClick={handleStartDemoCall}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent-signal)] px-3.5 py-2 text-xs font-medium text-[var(--accent-signal-ink)] hover:opacity-90 disabled:opacity-50"
              >
                <Headphones className="w-3.5 h-3.5" />
                {connectingDemo ? "Connecting..." : "Launch Browser Demo Call"}
              </button>
            </div>
          </div>

          <div
            ref={audioContainerRef}
            className={
              listeningCallId
                ? "rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-subtle)] p-3 space-y-2"
                : "hidden"
            }
          />

          {callsData?.active.length ? (
            <div className="space-y-4">
              {callsData.active.length > 1 && (
                <div className="flex flex-wrap gap-1.5">
                  {callsData.active.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => setSelectedLiveCallId(c.call_id)}
                      className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
                        (selectedLiveCallId || callsData.active[0]?.call_id) === c.call_id
                          ? "bg-[var(--ink-primary)] text-white"
                          : "bg-[var(--surface-subtle)] text-[var(--ink-secondary)]"
                      }`}
                    >
                      {(c.message as any)?.business_name || c.caller_number}
                    </button>
                  ))}
                </div>
              )}
              {callsData.active
                .filter(
                  (c) =>
                    callsData.active.length === 1 ||
                    c.call_id === (selectedLiveCallId || callsData.active[0]?.call_id)
                )
                .map((call) => (
                <div
                  key={call.id}
                  className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="space-y-0.5">
                      <div className="text-sm font-semibold text-[var(--ink-primary)]">
                        {(call.message as any)?.business_name || call.caller_number}
                      </div>
                      <div className="text-xs font-mono tabular-nums text-[var(--ink-muted)]">
                        {call.caller_number} | Room {call.call_id}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => startListening(call.call_id)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--ink-primary)] px-3.5 py-1.5 text-xs font-medium text-white hover:opacity-90"
                    >
                      <Volume2 className="w-3.5 h-3.5" />
                      {listeningCallId === call.call_id ? "Listening Live" : "Listen Live"}
                    </button>
                  </div>

                  {call.transcript && Array.isArray(call.transcript) && call.transcript.length > 0 ? (
                    <div className="max-h-48 overflow-y-auto rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-3 text-xs space-y-1.5">
                      {call.transcript.map((turn: any, idx: number) => (
                        <div key={idx} className="leading-relaxed">
                          <span className="font-semibold text-[var(--ink-primary)]">
                            {turn.role === "assistant" ? "Veda:" : "Prospect:"}
                          </span>{" "}
                          <span className="text-[var(--ink-secondary)]">{turn.text}</span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-3 py-2 text-xs text-[var(--ink-muted)]">
                      Waiting for live captions...
                    </div>
                  )}

                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={whisperText}
                      onChange={(e) => setWhisperText(e.target.value)}
                      placeholder="Whisper silent guidance to Veda mid-call..."
                      className="flex-1 rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-3 py-2 text-xs text-[var(--ink-primary)]"
                    />
                    <button
                      type="button"
                      onClick={() => handleSendWhisper(call.call_id)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--ink-primary)] px-4 py-2 text-xs font-medium text-white hover:opacity-90"
                    >
                      <Send className="w-3.5 h-3.5" />
                      Whisper
                    </button>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-8 text-center space-y-2">
              <p className="text-sm font-medium text-[var(--ink-primary)]">
                No active pitch calls right now
              </p>
              <p className="text-xs text-[var(--ink-secondary)] max-w-md mx-auto">
                Add a prospect in Prospect Intake to launch a browser demo call, or start a
                scheduled campaign from the Campaigns tab.
              </p>
            </div>
          )}
        </section>
      )}

      {/* TAB 2: PROSPECT INTAKE */}
      {activeTab === "intake" && (
        <section className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-0.5">
              <h2 className="text-base font-semibold text-[var(--ink-primary)]">
                Prospect Intake &amp; Website Extraction
              </h2>
              <p className="text-xs text-[var(--ink-secondary)]">
                Extract business details, email, and US prime calling window from one URL or a batch
                of 50–100 websites.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-0.5">
                <button
                  type="button"
                  onClick={() => setDialMode("dummy")}
                  className={`rounded-md px-3 py-1 text-xs font-medium ${
                    dialMode === "dummy"
                      ? "bg-[var(--surface-panel)] text-[var(--ink-primary)]"
                      : "text-[var(--ink-muted)]"
                  }`}
                >
                  Dev Dummy (+1555...)
                </button>
                <button
                  type="button"
                  onClick={() => setDialMode("real")}
                  className={`rounded-md px-3 py-1 text-xs font-medium ${
                    dialMode === "real"
                      ? "bg-[var(--accent-signal)] text-[var(--accent-signal-ink)]"
                      : "text-[var(--ink-muted)]"
                  }`}
                >
                  Live Real Phone
                </button>
              </div>
              <div className="inline-flex rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-0.5">
                <button
                  type="button"
                  onClick={() => setIntakeMode("single")}
                  className={`rounded-md px-3 py-1 text-xs font-medium ${
                    intakeMode === "single"
                      ? "bg-[var(--surface-panel)] text-[var(--ink-primary)]"
                      : "text-[var(--ink-muted)]"
                  }`}
                >
                  Single URL
                </button>
                <button
                  type="button"
                  onClick={() => setIntakeMode("bulk")}
                  className={`rounded-md px-3 py-1 text-xs font-medium ${
                    intakeMode === "bulk"
                      ? "bg-[var(--surface-panel)] text-[var(--ink-primary)]"
                      : "text-[var(--ink-muted)]"
                  }`}
                >
                  Bulk 50–100 URLs
                </button>
              </div>
            </div>
          </div>

          {intakeMode === "single" ? (
            <div className="flex flex-wrap gap-2">
              <input
                type="url"
                placeholder="https://flossandglossdental.com/"
                value={websiteUrl}
                onChange={(e) => setWebsiteUrl(e.target.value)}
                className="flex-1 min-w-[240px] rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
              />
              <button
                type="button"
                disabled={extracting}
                onClick={handleAutofillWebsite}
                className="rounded-lg bg-[var(--ink-primary)] px-4 py-2 text-xs font-medium text-white hover:opacity-90 disabled:opacity-50"
              >
                {extracting ? "Extracting..." : "Extract Details"}
              </button>
            </div>
          ) : (
            <div className="space-y-2.5 rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-4">
              <textarea
                rows={5}
                value={bulkUrlsText}
                onChange={(e) => setBulkUrlsText(e.target.value)}
                placeholder="Paste 50 to 100 prospect website URLs (one per line)..."
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-3 text-xs font-mono text-[var(--ink-primary)]"
              />
              <button
                type="button"
                disabled={extracting}
                onClick={handleBulkExtractWebsites}
                className="rounded-lg bg-[var(--ink-primary)] px-4 py-2 text-xs font-medium text-white hover:opacity-90 disabled:opacity-50"
              >
                {extracting ? "Extracting Batch..." : "Extract & Schedule Batch"}
              </button>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-2 border-t border-[var(--border-hairline)]">
            <label className="space-y-1 text-xs md:col-span-3">
              <span className="font-medium text-[var(--ink-secondary)]">Campaign Name</span>
              <input
                type="text"
                value={campaignName}
                onChange={(e) => setCampaignName(e.target.value)}
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
              />
            </label>

            <label className="space-y-1 text-xs">
              <span className="font-medium text-[var(--ink-secondary)]">
                Dial Phone (Dummy in Dev)
              </span>
              <input
                type="text"
                value={contact.phone_number}
                onChange={(e) => setContact({ ...contact, phone_number: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs font-mono text-[var(--ink-primary)]"
              />
            </label>

            <label className="space-y-1 text-xs">
              <span className="font-medium text-[var(--ink-secondary)]">Contact Name</span>
              <input
                type="text"
                placeholder="Dr. Patel"
                value={contact.recipient_name}
                onChange={(e) => setContact({ ...contact, recipient_name: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
              />
            </label>

            <label className="space-y-1 text-xs">
              <span className="font-medium text-[var(--ink-secondary)]">Business Name</span>
              <input
                type="text"
                placeholder="Floss & Gloss Dental"
                value={contact.business_name}
                onChange={(e) => setContact({ ...contact, business_name: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
              />
            </label>

            <label className="space-y-1 text-xs">
              <span className="font-medium text-[var(--ink-secondary)]">Industry</span>
              <input
                type="text"
                placeholder="dental clinic"
                value={contact.industry}
                onChange={(e) => setContact({ ...contact, industry: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
              />
            </label>

            <label className="space-y-1 text-xs">
              <span className="font-medium text-[var(--ink-secondary)]">
                Business Email (Calendar Invite)
              </span>
              <input
                type="email"
                placeholder="owner@business.com"
                value={contact.business_email}
                onChange={(e) => setContact({ ...contact, business_email: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
              />
            </label>

            <label className="space-y-1 text-xs">
              <span className="font-medium text-[var(--ink-secondary)]">Business Address</span>
              <input
                type="text"
                placeholder="Bedford, TX"
                value={contact.business_address}
                onChange={(e) => setContact({ ...contact, business_address: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
              />
            </label>

            <label className="space-y-1 text-xs md:col-span-3">
              <span className="font-medium text-[var(--ink-secondary)]">Pain Points</span>
              <input
                type="text"
                placeholder="missed lunch calls, after-hours leads"
                value={contact.pain_points}
                onChange={(e) => setContact({ ...contact, pain_points: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
              />
            </label>

            <label className="space-y-1 text-xs md:col-span-3">
              <span className="font-medium text-[var(--ink-secondary)]">Website Notes</span>
              <input
                type="text"
                placeholder="Reviews, services, ads, hours"
                value={contact.website_notes}
                onChange={(e) => setContact({ ...contact, website_notes: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
              />
            </label>
          </div>

          {(contact.extracted_phone || contact.scheduled_display) && (
            <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-subtle)] px-3 py-2 text-xs font-mono text-[var(--ink-secondary)] flex flex-wrap gap-4">
              {contact.extracted_phone && (
                <span>Live Phone: {contact.extracted_phone}</span>
              )}
              {contact.scheduled_display && (
                <span>US Window: {contact.scheduled_display}</span>
              )}
            </div>
          )}

          {queuedContacts.length > 0 && (
            <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-canvas)] overflow-hidden">
              <div className="px-3.5 py-2 border-b border-[var(--border-hairline)] flex items-center justify-between text-xs font-semibold text-[var(--ink-primary)]">
                <span>Queued Batch Preview ({queuedContacts.length})</span>
                <button
                  type="button"
                  onClick={() => setQueuedContacts([])}
                  className="text-[11px] font-medium text-rose-700 hover:underline"
                >
                  Clear All
                </button>
              </div>
              <div className="max-h-56 overflow-y-auto divide-y divide-[var(--border-hairline)]">
                {queuedContacts.map((qc, idx) => (
                  <div
                    key={idx}
                    className="px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-xs"
                  >
                    <div className="space-y-0.5">
                      <div className="font-semibold text-[var(--ink-primary)]">
                        {qc.business_name}{" "}
                        <span className="font-normal text-[var(--ink-muted)]">({qc.industry})</span>
                      </div>
                      <div className="font-mono text-[11px] text-[var(--ink-secondary)]">
                        {dialMode === "real" && qc.extracted_phone
                          ? qc.extracted_phone
                          : qc.phone_number}
                        {qc.business_email ? ` | ${qc.business_email}` : ""}
                        {qc.scheduled_display ? ` | ${qc.scheduled_display}` : ""}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        setQueuedContacts((prev) => prev.filter((_, i) => i !== idx))
                      }
                      className="rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-2.5 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-50 min-h-[32px]"
                    >
                      Remove
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
            <label className="flex items-center gap-2 text-xs text-[var(--ink-secondary)]">
              <input
                type="checkbox"
                checked={contact.consented}
                onChange={(e) => setContact({ ...contact, consented: e.target.checked })}
              />
              Opted-in business contact (compliance gate)
            </label>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={handleAddProspectToQueue}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-3.5 py-2 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--surface-subtle)]"
              >
                <Plus className="w-3.5 h-3.5" />
                Add to Batch ({queuedContacts.length})
              </button>
              <button
                type="button"
                disabled={connectingDemo}
                onClick={handleStartDemoCall}
                className="rounded-lg bg-[var(--accent-signal)] px-4 py-2 text-xs font-medium text-[var(--accent-signal-ink)] hover:opacity-90 disabled:opacity-50"
              >
                {connectingDemo ? "Connecting..." : "Test Demo Call"}
              </button>
              <button
                type="button"
                onClick={handleCreateCampaign}
                className="rounded-lg bg-[var(--ink-primary)] px-4 py-2 text-xs font-medium text-white hover:opacity-90"
              >
                Save Campaign
              </button>
            </div>
          </div>
        </section>
      )}

      {/* TAB 3: CAMPAIGNS */}
      {activeTab === "campaigns" && (
        <section className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-0.5">
              <h2 className="text-base font-semibold text-[var(--ink-primary)]">
                Outbound Pitch Campaigns
              </h2>
              <p className="text-xs text-[var(--ink-secondary)]">
                Contacts auto-dial in US morning and afternoon prime windows with 1–2 day retry on
                disconnects.
              </p>
            </div>
            <button
              type="button"
              onClick={handleRunDueCampaigns}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-3.5 py-2 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--surface-subtle)] min-h-[36px]"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Dial Due Now
            </button>
          </div>

          {campaigns.length > 0 ? (
            <div className="divide-y divide-[var(--border-hairline)]">
              {campaigns.map((c) => {
                const isExpanded = expandedCampaignId === c.id;
                const rows = campaignContacts[c.id] || [];
                return (
                  <div key={c.id} className="py-3 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="space-y-0.5">
                        <div className="text-sm font-semibold text-[var(--ink-primary)]">
                          {c.name}
                        </div>
                        <div className="text-xs font-mono tabular-nums text-[var(--ink-muted)]">
                          Status: {c.status} | Progress: {c.completed_contacts}/{c.total_contacts} |
                          Line: {c.caller_id}
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => handleToggleCampaignContacts(c.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-3 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--surface-subtle)]"
                        >
                          {isExpanded ? "Hide Leads" : "View Leads"}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleStartCampaign(c.id)}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent-signal)] px-3 py-1.5 text-xs font-medium text-[var(--accent-signal-ink)] hover:opacity-90"
                        >
                          <Play className="w-3 h-3" />
                          Start
                        </button>
                        <button
                          type="button"
                          onClick={() => handlePauseCampaign(c.id)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-3 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--surface-subtle)]"
                        >
                          <Pause className="w-3 h-3" />
                          Pause
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteCampaign(c.id)}
                          aria-label={`Delete campaign ${c.name}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50/70 px-2.5 py-1.5 text-xs font-medium text-rose-800 hover:bg-rose-100"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    {isExpanded && (
                      <div className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-canvas)] divide-y divide-[var(--border-hairline)]">
                        {rows.length > 0 ? (
                          rows.map((row) => (
                            <div
                              key={row.id}
                              className="p-3 flex flex-wrap items-center justify-between gap-2 text-xs"
                            >
                              <div className="space-y-0.5">
                                <div className="font-semibold text-[var(--ink-primary)]">
                                  {row.business_name}{" "}
                                  <span className="font-normal text-[var(--ink-muted)]">
                                    ({row.industry})
                                  </span>
                                </div>
                                <div className="font-mono tabular-nums text-[var(--ink-secondary)]">
                                  {row.phone_number}
                                  {row.business_email ? ` | ${row.business_email}` : ""} |{" "}
                                  {row.us_timezone}
                                </div>
                                <div className="text-[11px] text-[var(--ink-muted)]">
                                  Status: {row.status}
                                  {row.scheduled_local_display
                                    ? ` | Window: ${row.scheduled_local_display} / ${row.scheduled_ist_display}`
                                    : ""}
                                </div>
                              </div>
                              <div className="flex gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => handleRescheduleContact(c.id, row.id)}
                                  className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-2.5 py-1 text-[11px] font-medium text-[var(--ink-primary)] hover:bg-[var(--surface-subtle)]"
                                >
                                  <RefreshCw className="w-3 h-3" />
                                  +1d Retry
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleOptOutContact(c.id, row.id)}
                                  className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50/70 px-2.5 py-1 text-[11px] font-medium text-rose-800 hover:bg-rose-100"
                                >
                                  <Ban className="w-3 h-3" />
                                  Opt-Out
                                </button>
                              </div>
                            </div>
                          ))
                        ) : (
                          <div className="p-3 text-xs text-[var(--ink-muted)]">
                            No contacts in this campaign.
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="text-xs text-[var(--ink-muted)]">
              No campaigns created yet. Use Prospect Intake to build your first batch.
            </p>
          )}
        </section>
      )}

      {/* TAB 4: CALLS & LEADS */}
      {activeTab === "calls_leads" && (
        <section className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-0.5">
              <h2 className="text-base font-semibold text-[var(--ink-primary)]">
                Calls &amp; Leads Ledger
              </h2>
              <p className="text-xs text-[var(--ink-secondary)]">
                Every simulated, browser demo, and production call with audio playback and full
                transcript.
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(["all", "terminal_sim", "webrtc_demo", "production_outbound"] as const).map((f) => (
                <button
                  key={f}
                  type="button"
                  onClick={() => setSourceFilter(f)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                    sourceFilter === f
                      ? "bg-[var(--ink-primary)] text-white"
                      : "bg-[var(--surface-subtle)] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
                  }`}
                >
                  {f === "all"
                    ? "All"
                    : f === "terminal_sim"
                      ? "Terminal Sims"
                      : f === "webrtc_demo"
                        ? "Browser Demos"
                        : "Production"}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-3">
            {filteredLeads.map((item) => {
              const mins = Math.floor(item.duration_seconds / 60);
              const secs = item.duration_seconds % 60;
              const isExpanded = expandedCallId === item.call_id;
              return (
                <div
                  key={item.id}
                  className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-[var(--ink-primary)]">
                          {item.business_name}
                        </span>
                        {item.industry && (
                          <span className="rounded-md border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-2 py-0.5 text-[11px] text-[var(--ink-secondary)]">
                            {item.industry}
                          </span>
                        )}
                        <span className="rounded-md bg-[var(--surface-subtle)] px-2 py-0.5 text-[11px] font-mono text-[var(--ink-muted)]">
                          {item.source}
                        </span>
                      </div>
                      <div className="text-xs font-mono tabular-nums text-[var(--ink-muted)]">
                        {item.recipient_name} | {item.caller_number} | {mins}m {secs}s | Outcome:{" "}
                        {item.outcome || "unknown"}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        aria-label={`Outcome for ${item.business_name}`}
                        value={item.outcome || "completed"}
                        onChange={(e) => handleOutcomeChange(item.call_id, e.target.value)}
                        className="rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-2.5 py-1.5 text-xs font-medium text-[var(--ink-primary)] min-h-[36px] focus:outline-none focus:ring-2 focus:ring-[var(--accent-signal)]/25"
                      >
                        <option value="demo_booked">Demo Booked</option>
                        <option value="interested_followup">Interested Follow-Up</option>
                        <option value="completed">Completed</option>
                        <option value="no_answer">No Answer</option>
                        <option value="disconnected_early">Disconnected Early</option>
                        <option value="answered_opt_out">Opted Out</option>
                      </select>
                      <button
                        type="button"
                        onClick={() => setExpandedCallId(isExpanded ? null : item.call_id)}
                        className="rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-3 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--surface-subtle)] min-h-[36px]"
                      >
                        {isExpanded
                          ? "Hide Transcript"
                          : `Transcript (${item.transcript.length})`}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeleteCall(item.call_id)}
                        aria-label={`Delete call ${item.business_name}`}
                        className="inline-flex items-center rounded-lg border border-rose-200 bg-rose-50/70 px-2.5 py-1.5 text-xs font-medium text-rose-800 hover:bg-rose-100 min-h-[36px]"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  {item.recording_url && (
                    <audio controls preload="none" src={item.recording_url} className="w-full h-9" />
                  )}

                  {isExpanded && (
                    <div className="max-h-64 overflow-y-auto rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-3 space-y-1.5 text-xs">
                      {item.transcript.length ? (
                        item.transcript.map((turn, idx) => (
                          <div key={idx} className="leading-relaxed">
                            <span className="font-semibold text-[var(--ink-primary)]">
                              {turn.role === "assistant" ? "Veda:" : `${item.recipient_name}:`}
                            </span>{" "}
                            <span className="text-[var(--ink-secondary)]">{turn.text}</span>
                          </div>
                        ))
                      ) : (
                        <span className="text-[var(--ink-muted)]">
                          No transcript recorded for this call.
                        </span>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
            {filteredLeads.length === 0 && (
              <p className="text-xs text-[var(--ink-muted)]">No calls match this filter.</p>
            )}
          </div>
        </section>
      )}

      {/* TAB 5: CALENDAR & MANUAL BOOKING */}
      {activeTab === "calendar" && (
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-5">
          {/* Live Google Calendar Events (3 cols) */}
          <section className="lg:col-span-3 rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-0.5">
                <h2 className="text-base font-semibold text-[var(--ink-primary)]">
                  Google Calendar Schedule
                </h2>
                <p className="text-xs text-[var(--ink-secondary)]">
                  Upcoming 14 days from your connected Google Calendar (used to prevent
                  double-booking).
                </p>
              </div>
              <button
                type="button"
                onClick={loadAll}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-3 py-1.5 text-xs font-medium text-[var(--ink-primary)] hover:bg-[var(--surface-subtle)]"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Refresh
              </button>
            </div>

            {calendarData?.calendar_error && (
              <div className="rounded-lg border border-amber-300 bg-amber-50/70 px-3 py-2 text-xs text-amber-900">
                {calendarData.calendar_error}
              </div>
            )}

            <div className="space-y-2.5">
              {calendarData?.google_events.length ? (
                calendarData.google_events.map((ev) => (
                  <div
                    key={ev.id}
                    className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-3.5 flex flex-wrap items-center justify-between gap-2"
                  >
                    <div className="space-y-0.5">
                      <div className="text-sm font-semibold text-[var(--ink-primary)]">
                        {ev.summary}
                      </div>
                      <div className="text-xs font-mono tabular-nums text-[var(--ink-muted)]">
                        {ev.start ? new Date(ev.start).toLocaleString() : "TBD"}
                        {ev.attendees.length ? ` | ${ev.attendees.join(", ")}` : ""}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      {ev.hangout_link && (
                        <a
                          href={ev.hangout_link}
                          target="_blank"
                          rel="noreferrer"
                          className="rounded-lg bg-[var(--accent-signal)] px-2.5 py-1 text-[11px] font-medium text-[var(--accent-signal-ink)]"
                        >
                          Google Meet
                        </a>
                      )}
                      {ev.html_link && (
                        <a
                          href={ev.html_link}
                          target="_blank"
                          rel="noreferrer"
                          className="rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-2.5 py-1 text-[11px] font-medium text-[var(--ink-primary)]"
                        >
                          Open
                        </a>
                      )}
                    </div>
                  </div>
                ))
              ) : (
                <div className="rounded-xl border border-dashed border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-6 text-center text-xs text-[var(--ink-muted)]">
                  {calendarData?.connected
                    ? "No upcoming events in the next 14 days."
                    : "Connect Google Calendar above to view live events."}
                </div>
              )}
            </div>
          </section>

          {/* Manual Demo Booking + SMTP Email (2 cols) */}
          <section className="lg:col-span-2 rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-5 space-y-4 h-fit">
            <div className="space-y-0.5">
              <h2 className="text-base font-semibold text-[var(--ink-primary)]">
                Manual Demo Booking
              </h2>
              <p className="text-xs text-[var(--ink-secondary)]">
                Books onto Google Calendar, blocks conflicts, and sends SMTP confirmation email.
              </p>
            </div>

            <form onSubmit={handleManualBookingSubmit} className="space-y-3">
              <label className="block space-y-1 text-xs">
                <span className="font-medium text-[var(--ink-secondary)]">Prospect Name</span>
                <input
                  type="text"
                  required
                  placeholder="Dr. Patel"
                  value={manualBooking.customer_name}
                  onChange={(e) =>
                    setManualBooking({ ...manualBooking, customer_name: e.target.value })
                  }
                  className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
                />
              </label>

              <label className="block space-y-1 text-xs">
                <span className="font-medium text-[var(--ink-secondary)]">Business Name</span>
                <input
                  type="text"
                  placeholder="Floss & Gloss Dental"
                  value={manualBooking.business_name}
                  onChange={(e) =>
                    setManualBooking({ ...manualBooking, business_name: e.target.value })
                  }
                  className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
                />
              </label>

              <label className="block space-y-1 text-xs">
                <span className="font-medium text-[var(--ink-secondary)]">
                  Prospect Email (Invite + SMTP)
                </span>
                <input
                  type="email"
                  required
                  placeholder="owner@clinic.com"
                  value={manualBooking.customer_email}
                  onChange={(e) =>
                    setManualBooking({ ...manualBooking, customer_email: e.target.value })
                  }
                  className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
                />
              </label>

              <label className="block space-y-1 text-xs">
                <span className="font-medium text-[var(--ink-secondary)]">Date &amp; Time</span>
                <input
                  type="datetime-local"
                  required
                  value={manualBooking.start_at_local}
                  onChange={(e) =>
                    setManualBooking({ ...manualBooking, start_at_local: e.target.value })
                  }
                  className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs font-mono text-[var(--ink-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent-signal)]/25 focus:border-[var(--accent-signal)]"
                />
              </label>

              {freeSlots.length > 0 && (
                <div className="space-y-1">
                  <span className="text-[11px] font-medium text-[var(--ink-muted)]">
                    Open 30m Slots Today (filtered against Google Calendar)
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {freeSlots.slice(0, 6).map((slot) => {
                      const d = new Date(slot.start_iso);
                      const pad = (n: number) => String(n).padStart(2, "0");
                      const localVal = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
                      return (
                        <button
                          key={slot.start_iso}
                          type="button"
                          onClick={() =>
                            setManualBooking({ ...manualBooking, start_at_local: localVal })
                          }
                          className={`rounded-md border px-2 py-1 text-[11px] font-mono tabular-nums ${
                            manualBooking.start_at_local === localVal
                              ? "border-[var(--accent-signal)] bg-[var(--accent-signal)] text-[var(--accent-signal-ink)]"
                              : "border-[var(--border-hairline)] bg-[var(--surface-canvas)] text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
                          }`}
                        >
                          {d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              <label className="block space-y-1 text-xs">
                <span className="font-medium text-[var(--ink-secondary)]">Duration (mins)</span>
                <select
                  value={manualBooking.duration_minutes}
                  onChange={(e) =>
                    setManualBooking({
                      ...manualBooking,
                      duration_minutes: Number(e.target.value),
                    })
                  }
                  className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
                >
                  <option value={15}>15 minutes</option>
                  <option value={30}>30 minutes</option>
                  <option value={45}>45 minutes</option>
                </select>
              </label>

              <label className="block space-y-1 text-xs">
                <span className="font-medium text-[var(--ink-secondary)]">Notes</span>
                <input
                  type="text"
                  placeholder="Pain points or agenda"
                  value={manualBooking.notes}
                  onChange={(e) => setManualBooking({ ...manualBooking, notes: e.target.value })}
                  className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-primary)]"
                />
              </label>

              <button
                type="submit"
                disabled={bookingBusy}
                className="w-full rounded-lg bg-[var(--accent-signal)] px-4 py-2.5 text-xs font-medium text-[var(--accent-signal-ink)] hover:opacity-90 disabled:opacity-50"
              >
                {bookingBusy ? "Booking & Sending Email..." : "Confirm Demo & Send Invite"}
              </button>
            </form>
          </section>
        </div>
      )}
    </div>
  );
}
