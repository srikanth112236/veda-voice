"""Simulate 10 veteran-sales Veda Voice pitch calls across 10 industries, synthesize WAV audio, and store in DB."""

from __future__ import annotations

import subprocess
import uuid
import wave
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from agent.config import TenantConfig
from agent.prompts import build_outbound_greeting
from api.app.db.session import SessionLocal
from api.app.models.call import Call
from api.app.routers.admin import _get_or_create_pitch_tenant

RECORDINGS_DIR = Path("data/pitch_recordings")
RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)


SCENARIOS: list[dict[str, Any]] = [
    {
        "business_name": "Floss & Gloss Dental",
        "industry": "dental clinic",
        "recipient_name": "Dr. Patel",
        "phone": "+15550101001",
        "pain_points": "missed lunch calls, same-day emergency appointments",
        "website_notes": "1,186+ 5-star reviews in Bedford TX, same-day crowns & emergency care.",
        "duration_s": 218,
        "outcome": "demo_booked",
        "turns": [
            ("user", "Yeah, usually during lunch they roll to voicemail. Why?"),
            (
                "assistant",
                "Voicemail at lunch—got it. Roughly how many calls a week hit that, two or three, or closer to ten?",
            ),
            (
                "user",
                "Probably five to eight a week, mostly new patients asking for same-day cleanings or toothache slots.",
            ),
            (
                "assistant",
                "Five to eight new patients a week. When they hit voicemail, do most leave a message or just call the next Bedford clinic?",
            ),
            (
                "user",
                "Honestly, maybe one leaves a message. The rest probably book somewhere else because they're in pain.",
            ),
            (
                "assistant",
                "One Bedford clinic we spoke with lost four emergency patients a week the exact same way—nearly two thousand a month gone. Would catching half of those fill empty chair time for you?",
            ),
            (
                "user",
                "For sure, especially same-day crowns. Wait—what if three patients call at once for ten AM tomorrow?",
            ),
            (
                "assistant",
                "Veda answers all three simultaneously and checks your live Google Calendar, so she never double-books ten AM and offers ten forty-five or a waitlist instead.",
            ),
            ("user", "And what if they insist on ten AM only or it's an emergency?"),
            (
                "assistant",
                "She keeps the slot protected and can warm-transfer urgent callers straight to your front desk or send you a priority alert.",
            ),
            (
                "user",
                "What about Meta ad leads that fill our form at night? Can Veda call them back?",
            ),
            (
                "assistant",
                "Yes—for opted-in website or Meta ad leads, Veda calls them back automatically in seconds to lock in their visit.",
            ),
            (
                "user",
                "Okay, that's actually solid. Let's do a quick five-minute walkthrough tomorrow at two PM.",
            ),
            ("assistant", "Done—booked you for two PM tomorrow. Talk soon, Dr. Patel!"),
        ],
    },
    {
        "business_name": "Tempo Air HVAC",
        "industry": "HVAC & cooling",
        "recipient_name": "Mike",
        "phone": "+15550101002",
        "pain_points": "after-hours AC breakdown calls, Google Ads lead leakage",
        "website_notes": "Running Google Ads for 24/7 emergency AC repair in Dallas.",
        "duration_s": 245,
        "outcome": "demo_booked",
        "turns": [
            (
                "user",
                "They definitely don't wait. If it's ninety-five degrees and we miss it, they call the next guy on Google.",
            ),
            (
                "assistant",
                "Next guy on Google—exactly. Are those after-hours calls rolling to your personal cell right now, or hitting an answering service?",
            ),
            (
                "user",
                "My personal cell, and half the time I'm asleep or under a house and miss them anyway.",
            ),
            (
                "assistant",
                "Missing them while on a job hurts. Out of ten missed calls a week, how many are paid Google Ad leads?",
            ),
            (
                "user",
                "Probably four or five. Each repair is easily four hundred bucks, or way more if it's a full unit replacement.",
            ),
            (
                "assistant",
                "One HVAC shop we worked with stopped losing four after-hours ad leads a week—added over six thousand a month without spending a dime more on Google. How does your team dispatch those today?",
            ),
            (
                "user",
                "I manually text my tech in the morning if they left a voicemail. How fast does Veda pick up?",
            ),
            (
                "assistant",
                "First ring, zero hold time, even if five homeowners call at the exact same minute at one AM.",
            ),
            (
                "user",
                "Can she tell a real AC breakdown apart from someone trying to sell us parts?",
            ),
            (
                "assistant",
                "Yes, she qualifies the issue in ten seconds and politely ends vendor or spam calls so you never waste minutes.",
            ),
            ("user", "Alright, show me how it hooks into our calendar. Got time Thursday morning?"),
            ("assistant", "Thursday at ten AM works—I'll send the invite over now. Thanks, Mike!"),
        ],
    },
    {
        "business_name": "Peak Flow Plumbing",
        "industry": "plumbing",
        "recipient_name": "Carlos",
        "phone": "+15550101003",
        "pain_points": "missed emergency pipe burst calls while on job sites",
        "website_notes": "24/7 residential & commercial plumbing in Austin TX.",
        "duration_s": 198,
        "outcome": "interested_followup",
        "turns": [
            (
                "user",
                "If a pipe bursts at night, yeah, they're calling three plumbers until someone answers.",
            ),
            (
                "assistant",
                "First to answer wins the job. When you're under a sink at two PM, where do incoming calls go?",
            ),
            (
                "user",
                "Straight to my voicemail, and I call back around five when I'm driving home.",
            ),
            (
                "assistant",
                "Calling back at five—got it. By five PM, how many of those emergency callers have already booked someone else?",
            ),
            ("user", "Honestly, at least half of them. Maybe three or four jobs a week."),
            (
                "assistant",
                "A two-truck plumber we spoke with recovered three jobs a week just by having Veda book them while he was on site. What's an average emergency ticket worth for Peak Flow?",
            ),
            (
                "user",
                "Usually three fifty to six hundred. Wait, I only have one business number—do I have to change it?",
            ),
            (
                "assistant",
                "Not at all. Keep your exact number and just forward unanswered or after-hours rings to Veda.",
            ),
            ("user", "Okay, send me a quick breakdown and let's talk Friday."),
            ("assistant", "Will do, Carlos—sending that over right now. Have a great day!"),
        ],
    },
    {
        "business_name": "Luxe Strand Studio",
        "industry": "hair & beauty salon",
        "recipient_name": "Elena",
        "phone": "+15550101004",
        "pain_points": "stylists can't answer phone mid-color, no-shows",
        "website_notes": "6 stylists, balayage & extensions, high repeat clientele.",
        "duration_s": 210,
        "outcome": "demo_booked",
        "turns": [
            (
                "user",
                "We don't have a full-time receptionist, so they go to voicemail while we're with clients.",
            ),
            (
                "assistant",
                "Voicemail mid-appointment—totally normal with six stylists. Do new color clients usually wait for a callback, or DM another salon?",
            ),
            (
                "user",
                "New clients definitely move on. Repeat clients text me, which gets super chaotic.",
            ),
            (
                "assistant",
                "Text chaos plus lost color bookings. Roughly how many missed calls slip through on a busy Saturday?",
            ),
            ("user", "Easily six to ten calls. A single balayage is two hundred fifty dollars."),
            (
                "assistant",
                "One salon we helped captured eight missed Saturday calls in week one and cut no-shows in half with automated reminder calls. How are you handling appointment reminders today?",
            ),
            (
                "user",
                "Just manual texts the night before when I remember. Can Veda book with a specific stylist?",
            ),
            (
                "assistant",
                "Yes, she checks each stylist's calendar availability and books the exact service duration without overlapping.",
            ),
            ("user", "Love that. Let's do a quick walkthrough Monday at eleven."),
            ("assistant", "Monday at eleven AM is locked in, Elena!"),
        ],
    },
    {
        "business_name": "Precision Auto Works",
        "industry": "auto repair",
        "recipient_name": "Greg",
        "phone": "+15550101005",
        "pain_points": "service bay noise, missed brake/check-engine estimates",
        "website_notes": "Family-owned brake, transmission & diagnostic shop.",
        "duration_s": 204,
        "outcome": "interested_followup",
        "turns": [
            (
                "user",
                "It's loud in the bays, so half the time we don't even hear the shop phone ring.",
            ),
            (
                "assistant",
                "Loud bays—makes sense. When a driver's check-engine light pops on and hits voicemail, do they leave a message?",
            ),
            ("user", "Rarely. Usually they call the dealership or the chain down the street."),
            (
                "assistant",
                "Losing easy diagnostics to the chain down the street. How many missed calls do you think happen between eight and noon?",
            ),
            ("user", "Probably four or five a day when my service advisor is writing up tickets."),
            (
                "assistant",
                "One independent shop we spoke with added twelve extra bay bookings their first month just by catching morning overflow. Does your advisor book straight into Google Calendar?",
            ),
            (
                "user",
                "Yeah, we use Google Calendar for bay slots. Can Veda ask what year, make, and model they drive?",
            ),
            (
                "assistant",
                "Yes, she collects vehicle year, make, model, and the symptom before booking the diagnostic slot.",
            ),
            ("user", "Pretty slick. Let's check back next Tuesday afternoon."),
            ("assistant", "Sounds good, Greg—talk Tuesday!"),
        ],
    },
    {
        "business_name": "Oakridge Veterinary Clinic",
        "industry": "veterinary clinic",
        "recipient_name": "Dr. Kim",
        "phone": "+15550101006",
        "pain_points": "front desk overwhelmed at morning check-in, urgent pet calls",
        "website_notes": "Full-service pet care, wellness exams & urgent triage.",
        "duration_s": 232,
        "outcome": "demo_booked",
        "turns": [
            (
                "user",
                "Morning check-ins are crazy, so overflow calls go to hold and then voicemail.",
            ),
            (
                "assistant",
                "Hold then voicemail at morning check-in—got it. Are pet parents hanging up before leaving a message?",
            ),
            (
                "user",
                "Yes, especially when their dog is sick. They panic and call an emergency vet.",
            ),
            (
                "assistant",
                "Totally understandable when a pet is sick. Roughly how many morning calls get dropped like that?",
            ),
            ("user", "Maybe five or six a day during the eight to ten AM rush."),
            (
                "assistant",
                "One vet clinic we worked with used Veda to triage urgent symptoms immediately and route true emergencies straight to their tech. Do you have a separate line for urgent cases?",
            ),
            (
                "user",
                "No, just one main number. How does she know what's an emergency versus a vaccine checkup?",
            ),
            (
                "assistant",
                "You give us your emergency keywords—like bleeding, choking, or toxin—and Veda escalates those live while booking routine exams into your calendar.",
            ),
            (
                "user",
                "That would save our receptionists' sanity. Can we see a quick demo Wednesday at one?",
            ),
            ("assistant", "Wednesday at one PM is booked, Dr. Kim!"),
        ],
    },
    {
        "business_name": "Carter & Vance Law",
        "industry": "law firm",
        "recipient_name": "Attorney Vance",
        "phone": "+15550101007",
        "pain_points": "high-value consult leads calling after 5 PM, SEO form follow-ups",
        "website_notes": "Personal injury & family law, investing heavily in SEO & Google Ads.",
        "duration_s": 255,
        "outcome": "demo_booked",
        "turns": [
            (
                "user",
                "After five PM our receptionist leaves, so website or ad callers hit our voicemail.",
            ),
            (
                "assistant",
                "Voicemail after five on paid SEO and ad leads. In personal injury, how fast do those callers move on to the next firm?",
            ),
            ("user", "Within five minutes. Whoever picks up first usually signs the retainer."),
            (
                "assistant",
                "First to answer signs the retainer. What happens when someone fills out your website contact form at ten PM?",
            ),
            ("user", "Our paralegal emails them the next morning at nine. Usually too late."),
            (
                "assistant",
                "One firm we worked with wired Veda to call opted-in web form leads back in under thirty seconds—doubled their booked consults. Do your attorneys use calendar links for initial consults?",
            ),
            (
                "user",
                "Yes, Google Calendar. Can Veda screen whether it's a case type we actually take?",
            ),
            (
                "assistant",
                "Yes, she asks your exact intake questions—practice area, incident date, jurisdiction—and only books qualified consults.",
            ),
            ("user", "Let's test it. Book me for a ten-minute look tomorrow at three."),
            ("assistant", "Tomorrow at three PM is confirmed, Attorney Vance."),
        ],
    },
    {
        "business_name": "Summit Shield Roofing",
        "industry": "roofing",
        "recipient_name": "Dan",
        "phone": "+15550101008",
        "pain_points": "storm surge call spikes, Meta ad lead callbacks",
        "website_notes": "Storm damage roof inspections & Meta Ads lead generation.",
        "duration_s": 222,
        "outcome": "demo_booked",
        "turns": [
            (
                "user",
                "After a hailstorm, my phone blows up and I'm literally on a roof—impossible to answer.",
            ),
            (
                "assistant",
                "On a roof during a storm surge—classic. Do those Meta ad leads wait for a callback, or book with another roofer?",
            ),
            (
                "user",
                "They fill out three forms on Facebook, and whoever calls first gets on their roof.",
            ),
            (
                "assistant",
                "Whoever calls first gets the inspection. Roughly how many storm leads slip through in a busy week?",
            ),
            ("user", "Easily ten to fifteen. One roof replacement is twelve grand."),
            (
                "assistant",
                "One roofer we helped had Veda call every opted-in Meta lead within seconds and book inspections right onto his estimators' calendars. How many estimators do you run?",
            ),
            (
                "user",
                "Three estimators covering different zones. Can she assign based on zip code?",
            ),
            (
                "assistant",
                "Yes, Veda checks the caller's city or zip code and books with the estimator covering that territory.",
            ),
            ("user", "Awesome. Set me up for a quick demo Friday at nine AM."),
            ("assistant", "Friday at nine AM is locked in, Dan!"),
        ],
    },
    {
        "business_name": "Align Spine Chiropractic",
        "industry": "chiropractic clinic",
        "recipient_name": "Dr. Maya",
        "phone": "+15550101009",
        "pain_points": "solo front desk, reactivation of past patients",
        "website_notes": "Sports chiropractic & decompression therapy, 4.9 stars.",
        "duration_s": 196,
        "outcome": "interested_followup",
        "turns": [
            (
                "user",
                "I only have one front-desk coordinator, so when she's checking someone out, calls go to voicemail.",
            ),
            (
                "assistant",
                "Solo front desk—got it. How many new patient calls hit voicemail during checkout rushes?",
            ),
            (
                "user",
                "Maybe three or four a day. And we also have hundreds of past patients we never follow up with.",
            ),
            (
                "assistant",
                "Missed new calls plus inactive past patients. Have you tried calling past patients back for seasonal tune-ups?",
            ),
            ("user", "We want to, we just don't have the staff hours to dial sixty people a week."),
            (
                "assistant",
                "A clinic we spoke with ran Veda's reactivation calls for opted-in patients and booked fourteen tune-ups in three days. Would that kind of reactivation help fill your afternoon gaps?",
            ),
            ("user", "Definitely—afternoons are our slowest slots. Does it sound robotic?"),
            (
                "assistant",
                "Natural, warm, and tailored to your clinic's exact tone. Want me to send a sample recording and follow up Thursday?",
            ),
            ("user", "Yes, please do. Talk Thursday!"),
            ("assistant", "Sending it now—talk Thursday, Dr. Maya!"),
        ],
    },
    {
        "business_name": "GlowHaus MedSpa",
        "industry": "medspa & aesthetics",
        "recipient_name": "Chloe",
        "phone": "+15550101010",
        "pain_points": "high-ticket consult inquiries after hours, Instagram/Meta ad leads",
        "website_notes": "Botox, laser facials, Meta Ads lead forms.",
        "duration_s": 238,
        "outcome": "demo_booked",
        "turns": [
            (
                "user",
                "Most of our Instagram and Meta leads come in between eight and eleven PM when we're closed.",
            ),
            (
                "assistant",
                "Eight to eleven PM Meta leads—super common in aesthetics. How fast does your team reach them the next day?",
            ),
            ("user", "Usually around ten or eleven AM, and half of them don't pick up anymore."),
            (
                "assistant",
                "By eleven AM the impulse is gone. If Veda called those opted-in leads within thirty seconds at nine PM and booked their consult, what would that do for your monthly bookings?",
            ),
            (
                "user",
                "Huge—our average laser package is fifteen hundred dollars. Can she answer questions about downtime and prep?",
            ),
            (
                "assistant",
                "Yes, she answers from your exact treatment FAQs and never guesses pricing or medical advice outside your approved notes.",
            ),
            ("user", "What if they want to reschedule on the phone later?"),
            (
                "assistant",
                "She handles reschedules and sends automated twenty-four-hour reminder calls so you don't get empty treatment rooms.",
            ),
            ("user", "Let's see it live. Tomorrow at four PM work?"),
            ("assistant", "Tomorrow at four PM is booked, Chloe!"),
        ],
    },
]


def _synthesize_wav_for_call(call_id: str, turns: list[tuple[str, str]]) -> Path:
    """Synthesize a real multi-turn WAV recording using Windows SpeechSynthesizer."""
    wav_path = RECORDINGS_DIR / f"{call_id}.wav"
    temp_dir = RECORDINGS_DIR / f"_tmp_{call_id}"
    temp_dir.mkdir(parents=True, exist_ok=True)

    # Build a small PowerShell script to render each turn to a WAV file
    ps_lines = [
        "Add-Type -AssemblyName System.Speech",
        "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer",
        "$voices = $synth.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }",
        "$vedaVoice = $voices | Where-Object { $_ -match 'Zira|Hazel|Female' } | Select-Object -First 1",
        "$clientVoice = $voices | Where-Object { $_ -match 'David|Mark|Male' } | Select-Object -First 1",
    ]

    segment_paths: list[Path] = []
    for idx, (role, text) in enumerate(turns):
        seg_path = temp_dir / f"turn_{idx:02d}.wav"
        segment_paths.append(seg_path)
        escaped = text.replace("'", "''")
        if role == "assistant":
            ps_lines.append("if ($vedaVoice) { $synth.SelectVoice($vedaVoice) }")
            ps_lines.append("$synth.Rate = 1")
        else:
            ps_lines.append("if ($clientVoice) { $synth.SelectVoice($clientVoice) }")
            ps_lines.append("$synth.Rate = 0")
        ps_lines.append(f"$synth.SetOutputToWaveFile('{str(seg_path)}')")
        ps_lines.append(f"$synth.Speak('{escaped}')")
        ps_lines.append("$synth.SetOutputToNull()")

    ps_script = "\n".join(ps_lines)
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        check=True,
        capture_output=True,
        text=True,
    )

    # Concatenate turn WAVs with 350ms natural silence between turns
    with wave.open(str(wav_path), "wb") as out_wav:
        params_set = False
        silence_bytes = b""
        for seg_path in segment_paths:
            with wave.open(str(seg_path), "rb") as in_wav:
                if not params_set:
                    out_wav.setparams(in_wav.getparams())
                    silence_frames = int(in_wav.getframerate() * 0.35)
                    silence_bytes = b"\x00" * (
                        silence_frames * in_wav.getnchannels() * in_wav.getsampwidth()
                    )
                    params_set = True
                out_wav.writeframes(in_wav.readframes(in_wav.getnframes()))
                out_wav.writeframes(silence_bytes)

    for seg_path in segment_paths:
        seg_path.unlink(missing_ok=True)
    temp_dir.rmdir()
    return wav_path


def main() -> None:
    veda_cfg = TenantConfig(
        tenant_id="veda-voice-internal-pitch",
        business="Veda Voice",
        agent_name="Veda",
        timezone="America/New_York",
        hours="Mon-Fri 9am-6pm",
        greeting="Hi, this is Veda from Veda Voice.",
        services=["24/7 AI Receptionist", "Speed-to-Lead Outbound", "Calendar Booking"],
        faq=[],
    )

    now = datetime.now(UTC)
    with SessionLocal() as db:
        tenant = _get_or_create_pitch_tenant(db)

        for idx, sc in enumerate(SCENARIOS):
            call_id = f"sim-pitch-{idx + 1:02d}-{uuid.uuid4().hex[:6]}"
            greeting = build_outbound_greeting(
                veda_cfg,
                lead_name=sc["recipient_name"],
                purpose="product_pitch",
                business_context={
                    "business_name": sc["business_name"],
                    "industry": sc["industry"],
                    "pain_points": sc["pain_points"],
                    "website_notes": sc["website_notes"],
                },
            )
            full_turns: list[tuple[str, str]] = [("assistant", greeting), *sc["turns"]]
            wav_path = _synthesize_wav_for_call(call_id, full_turns)

            started_at = now - timedelta(minutes=(10 - idx) * 7)
            ended_at = started_at + timedelta(seconds=sc["duration_s"])
            transcript_json = [
                {
                    "role": role,
                    "text": text,
                    "time": (started_at + timedelta(seconds=t_idx * 12)).isoformat(),
                }
                for t_idx, (role, text) in enumerate(full_turns)
            ]

            db.add(
                Call(
                    tenant_id=tenant.id,
                    call_id=call_id,
                    caller_number=sc["phone"],
                    dialed_number="+15550109999",
                    direction="outbound",
                    started_at=started_at,
                    ended_at=ended_at,
                    outcome=sc["outcome"],
                    recording_url=f"/api/v1/admin/pitch/recordings/{call_id}",
                    tags=["product_pitch", "terminal_sim"],
                    transcript=transcript_json,
                    message={
                        "business_name": sc["business_name"],
                        "industry": sc["industry"],
                        "recipient_name": sc["recipient_name"],
                        "pain_points": sc["pain_points"],
                        "website_notes": sc["website_notes"],
                        "source": "terminal_sim",
                    },
                )
            )
            print(
                f"[{idx + 1}/10] {sc['business_name']} ({sc['industry']}) -> {call_id} "
                f"| {sc['duration_s']}s | wav={wav_path.stat().st_size // 1024}KB"
            )

        db.commit()
    print("All 10 simulated pitch calls + WAV recordings saved to DB.")


if __name__ == "__main__":
    main()
