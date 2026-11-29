# AAJEEVIKA SAATHI (आजीविका साथी)

**An AI voice assistant for livelihood mapping and NSQF-aligned skilling recommendations for Scheduled Caste
communities under the Grant-in-Aid (GIA) component of PM-AJAY.** Built for Smart India Hackathon.

Beneficiaries don't fill in a form. They have a short, friendly voice conversation in their own language.
The assistant builds a livelihood profile from that conversation. It then recommends explained, region-aware
NSQF courses, lists skill gaps, nearby training centres and relevant government schemes, and records
interest for follow-up. District officials get a dashboard to track the pipeline from interview to placement
and to plan training batches.

## Quick start (one command, no keys needed)

```bash
git clone https://github.com/AnkitkumarRandon/voiceforgov.git
cd voiceforgov
docker compose up --build
```

Open **http://localhost:8000** in Chrome or Edge, pick a language, tap the mic and speak.
The admin dashboard is at **http://localhost:8000/admin** (password: `change-me`, or your `ADMIN_TOKEN`).

* No `.env` file or API key is needed. Speech recognition and read-aloud run in the browser, and answers are
  understood by built-in multilingual rules. The main screen notes which optional keys are not set.
* Optional extras: copy `.env.example` to `.env` and add `GEMINI_API_KEYS` (free-form understanding,
  personalised summaries) or `SARVAM_API_KEY` (Indian-language server speech, WhatsApp voice notes).
* The mic needs `localhost` or HTTPS (a browser rule). On another device, use the live link or an HTTPS tunnel.


| Need from the problem statement | How Saathi handles it |
|---|---|
| Voice-first, no forms, low literacy | A 12-question empathetic interview. Users can speak (browser speech recognition, or server STT for voice notes), type, or tap big option chips. Every reply is also read aloud. |
| Regional languages & dialects | English, Hindi, Marathi, Bengali, Tamil, Telugu. Understands Hinglish and romanised speech, dialect words (e.g. *mochi*, *dihadi*, *kheti*), and native-script digits. Optionally Gemini understands free code-mixed speech. |
| Collect education, family occupation, current work, skills/interests, mobility, physical constraints, self vs wage preference, location | All captured as structured slots. Facts volunteered early (e.g. "I'm 24, 10th pass, from Bihar") fill later questions automatically. |
| AI/ML profiling & recommendation | An explainable hybrid recommender (see below) over 50 NSQF qualifications. It outputs a score breakdown, reasons in the user's language, skill gaps, foundation gaps, RPL eligibility and bridge-course flags. |
| Region-specific opportunities | A state × sector demand index weights the ranking, and training centres are matched by state and district. |
| IVR for feature phones | `/ivr/voice` and `/ivr/gather` return TwiML. There is a DTMF language menu, "press 1 for…" options, speech input, keypad age entry, 0 to skip, and a repeat on silence. |
| WhatsApp voice notes | `/whatsapp/webhook` (Twilio format) takes text or voice notes (transcribed by Gemini or Sarvam) and **answers with voice notes** in the person's language (Gemini/Sarvam TTS), plus the option numbers as text. Falls back to text if speech fails. |
| Kiosk / lightweight mobile | A ~15 KB vanilla-JS PWA with offline app shell. `/?kiosk=1` gives large text and auto-reset. |
| GIA issues: road map & planning | **Perspective plan**: district-wise training need from recommendations, suggested batches, and gaps where no training partner exists. |
| GIA issues: placement after skilling | Enrolment pipeline (interested → enrolled → in training → completed / dropped → placed / self-employed), with employer and income. The dashboard shows placement and dropout rates. |
| GIA issues: coordination, ground support | A registry of training partners, employers, financial consultants, field coordinators and departments. Coordinators can be assigned and CSV exported for the corporation or ministry. |
| Financial linkage | Scheme matching: PM-AJAY GIA, PM-DAKSH, PMKVY (incl. RPL), DDU-GKY, NSFDC, PMEGP, MUDRA, Stand-Up India, PM Vishwakarma (traditional artisans), NAMASTE (sanitation workers). |

## Design
The "mitti" (earth) visual language: handmade-paper cream, terracotta, turmeric, indigo and leaf green, a serif Devanagari display face, and film grain. It is plain WebGL in `web/fx.js` (~12 KB, no libraries):
* **Flowing gradient background:** domain-warped noise at low resolution (~20 fps). The technique is inspired by [ruucm/shadergradient](https://github.com/ruucm/shadergradient) (MIT).
* **Saathi's voice orb:** a ray-marched liquid-metal sphere that is also the mic button. It breathes when idle, ripples while listening, pulses while speaking and swirls while thinking. Inspired by [paper-design/liquid-logo](https://github.com/paper-design/liquid-logo).
* **Liquid glass:** the input bar, chips and buttons use backdrop blur plus SVG displacement refraction (Chromium), with frosted glass elsewhere. After [dashersw/liquid-glass-js](https://github.com/dashersw/liquid-glass-js) (MIT).
* **Accessibility and low-end phones:** everything falls back to static CSS (including a CSS orb) with reduced motion, Data Saver, ≤2 GB RAM, no WebGL, or `?lite=1`. Rendering pauses when the tab is hidden.

## Architecture

```
 Web / Kiosk PWA ─┐
 WhatsApp (Twilio)─┼──► FastAPI ──► Interview engine ──► NLU (rules + optional Gemini)
 IVR (TwiML) ──────┤                     │
 SMS/USSD gateway ─┘                     ▼
                                 Recommender ──► NSQF catalogue, state demand index, centres, schemes
                                         │
                                  SQLite (beneficiaries, sessions, transcripts,
                                  recommendations, enrolments, partners)
                                         │
                                  Admin API + dashboard (/admin)
```

* `app/interview.py` is a channel-agnostic slot-filling conversation engine with empathetic acknowledgements, retries, skips and restart.
* `app/nlu.py` handles offline multilingual understanding: an option lexicon in 6 scripts plus romanised Hindi, number words, native digits, and "volunteered fact" extraction.
* `app/llm.py` is the optional **Gemini** layer. It extracts structured facts (JSON-schema output) from free, dialect-heavy speech and writes a short spoken counsellor summary in the user's language. It **rotates across multiple API keys**: when a key hits its rate/quota limit (HTTP 429) it cools down for Google's suggested delay (about 1 hour for daily quotas) and the next key is used. Invalid keys are disabled, and when every key is limited or overloaded on a model, or the model name is unknown, the next model is tried. Cooldowns are tracked per key and model, since Gemini quotas are per model. If every key is exhausted, the built-in rules take over.
* `app/recommender.py` is the explainable scorer:
  `interest 35 + family/traditional occupation 15 + regional demand 20 + self/wage fit 10 + mobility 10 + education/NSQF-level fit 10`.
  Physical constraints and minimum age are hard filters. Education below the minimum is kept but flagged "bridge course". Results are capped at 2 per sector for diversity.
* `app/speech.py` does server STT (Sarvam `saarika`, else Gemini audio) for WhatsApp voice notes and browsers without Web Speech. `app/tts.py` speaks WhatsApp replies (Sarvam `bulbul`, else Gemini TTS), caches each spoken segment and encodes MP3 with `lameenc`. It is isolated so Bhashini or AI4Bharat IndicConformer can be swapped in.

### Prior work reviewed
Earlier SIH attempts at this problem statement informed the design:
[Saksham](https://github.com/varuntutejaa/Saksham) (NQR/PM-AJAY data, lexicon-based skill mapping, graceful offline fallbacks),
[RojiSetu](https://github.com/shridhar-1/rojisetu) (empathetic conversation, admin view of plan gaps),
[livelihood_SIH](https://github.com/sjkaran/livelihood_SIH) and [Aajeevika-Saathi (CoderDebajyoti)](https://github.com/CoderDebajyoti/Aajeevika-Saathi).
Saathi combines their strongest ideas and adds several things those projects did not show: real IVR/DTMF and WhatsApp channels, RPL and bridge-course detection, scheme matching, perspective planning and placement tracking.
For production speech, [AI4Bharat](https://ai4bharat.iitm.ac.in/) IndicConformer/IndicTTS and Bhashini are the natural open models to plug in.

## Deploy
See **[DEPLOY.md](DEPLOY.md)**: an HTTPS tunnel from your laptop, one-click Render (`render.yaml`), and the Twilio IVR ("Call me") and WhatsApp sandbox demos.

## Run it

Requires **Python 3.10+** (macOS ships 3.9 - install 3.12 from python.org or `brew install python@3.12`).

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
ADMIN_TOKEN=secret uvicorn app.main:app --reload
# Beneficiary app:  http://localhost:8000/        (kiosk: /?kiosk=1)
# Admin dashboard:  http://localhost:8000/admin   (token: secret, click "Add demo data")
# API docs:         http://localhost:8000/docs
```

Docker: `docker build -t saathi . && docker run -p 8000:8000 -e ADMIN_TOKEN=secret -v saathi:/data saathi`

Tests: `pytest` (77 tests cover NLU, i18n completeness, the recommender, web/WhatsApp/IVR flows, admin and the Gemini key rotation).

### Configuration
Copy `.env.example` to `.env` and fill it in; the app reads `.env` automatically.
Run `python scripts/check_gemini_keys.py` to check every Gemini key (valid? rate-limited? which models it can use).
The admin API `GET /api/admin/llm-status` shows live key status (ready / cooling_down / disabled).

| Variable | Purpose |
|---|---|
| `ADMIN_TOKEN` | Admin dashboard/API token (**change it**) |
| `DB_PATH` | SQLite file |
| `GEMINI_API_KEYS` | Optional: one or more Gemini keys, comma-separated (or `GEMINI_API_KEY_1`, `GEMINI_API_KEY_2`, …). Keys rotate automatically when a limit is hit |
| `GEMINI_MODELS` | Models tried in order (default `gemini-flash-latest,gemini-flash-lite-latest,gemini-2.5-flash`; quotas are per model, so the next model is used when every key is limited or overloaded on one) |
| `SARVAM_API_KEY` | Optional: Indic speech-to-text and text-to-speech (otherwise Gemini is used) |
| `WHATSAPP_REPLY_MODE` | `voice` (default: voice note + option numbers), `voice-only` (one message per turn), `voice+text`, or `text` |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` | Optional: download WhatsApp media, send voice-note replies and follow-ups |
| `PUBLIC_BASE_URL` | Absolute callback URLs for IVR |

### Connecting channels
* **IVR:** point a Twilio (or TwiML-compatible) number's voice webhook to `POST {BASE}/ivr/voice`.
* **WhatsApp:** point the Twilio WhatsApp sender's inbound webhook to `POST {BASE}/whatsapp/webhook`.
* **Other providers (Exotel, Gupshup, Meta Cloud API, SMS/USSD):** bridge to `POST /api/channels/{sms|ussd|whatsapp|partner}/message` with `{"sender": "...", "text": "..."}`. It returns `{"reply": "..."}`.

## Key API
| Method | Path | |
|---|---|---|
| POST | `/api/sessions` | start interview `{lang, channel}` |
| POST | `/api/sessions/{id}/messages` | `{text}` or `{choice: [option keys]}` |
| POST | `/api/sessions/{id}/interest` | register interest in recommendation *n* |
| POST | `/api/recommend` | stateless recommendation for partner portals |
| GET | `/api/courses`, `/api/centres`, `/api/schemes`, `/api/states` | reference data |
| GET | `/api/admin/stats`, `/beneficiaries`, `/enrollments`, `/perspective-plan`, `/partners`, `/export/beneficiaries.csv` | admin (header `X-Admin-Token`) |

## Empathetic replies, local economy, follow-ups
* **Empathetic replies:** When Gemini is on, the same call that understands each spoken or typed answer also writes one short, warm reply in the user's language, reacting to what they actually said. The fixed phrases remain as a fallback, and tapped options use them directly.
* **Local economic realities:** The interview also asks about family assets (land, livestock, sewing machine, tools, shop space, smartphone, bank account). It asks about start-up money only if the person is open to their own business, and asks what work is in demand nearby. Recommendations use these: owned assets give a head start, low capital points to PM-AJAY GIA / NSFDC / MUDRA support, local demand adds a boost, and a missing bank account adds a Jan Dhan step.
* **Follow-ups (dropout and placement):** Choosing a course queues a confirmation plus check-ins at 7, 30 and 90 days in the user's language. They are sent free from a coordinator's own phone via one-tap WhatsApp/SMS links in **Admin → Follow-ups**, or automatically through Twilio if `TWILIO_FROM` is set. Replies of 1–4 on WhatsApp/SMS, or answers recorded after a phone call, update the enrolment (enrolled / in training / dropped / placed / self-employed) and flag people who need help.

## Government outcome data (data.gov.in)
`app/data/govdata/pmkvy_state_placement_2017_22.json` holds **State/UTs-wise PMKVY placement (PMKVY 2.0 & 3.0), 2017-18 to 2021-22** from data.gov.in.
Yearly "Placement %" can exceed 100% (people placed in one year were certified in an earlier one), so Saathi uses a **pooled 5-year rate** per state: total placed ÷ total certified, over years where both are reported.
* **Recommendations:** in states placing more trainees than the national average (52.2%), salaried-job courses get a boost with the reason *"In your state, X% of PMKVY-trained people got placed"*. Where placement is well below average, self-employment courses get more weight instead.
* **Results screen:** shows the state's rate against the national rate, linked to the source.
* **Admin overview:** shows the state or national PMKVY benchmark next to the programme's own placement rate.

## Local job openings
Coordinators, SC corporations and partner employers post real openings in **Admin → Jobs** (title, employer, district, qualifying NSQF courses, pay, openings, contact, expiry).
Beneficiaries see **"Jobs near you"** under matching recommendations, in the same state with their district first. Follow-ups flag how many openings match people who are looking for work.
Every results page also links to the National Career Service portal (ncs.gov.in), where the beneficiary searches themselves.
NCS data is not scraped: its search API needs a personal login and encrypts requests, so integrating it needs an official partner API agreement.

## Real training centres (Skill India Digital Hub)
```bash
python scripts/import_sidh_centres.py --fetch --states RAJASTHAN "UTTAR PRADESH" --max-pages 5
# or, from pages captured with scripts/fetch_sidh_centres.py:
python scripts/import_sidh_centres.py --from-raw
```
The importer calls the public SIDH training-centre API, keeps only records for the requested state, and maps each centre's trades onto the app's NSQF courses. It saves the result to `app/data/centres_sidh.json`.
Imported states use real centres (name, type, district, address, contact number, source); other states keep the sample centres. Personal SPOC names and emails are not stored.

## Data: read before production
* `app/data/nsqf_courses.json` is a **curated seed** of 50 NSQF qualifications. Verify QP codes and levels against the
  [National Qualifications Register](https://nqr.gov.in) and the PM-AJAY course list, or load the official list with
  `python scripts/import_courses.py courses.csv`.
* `app/data/regional.json` holds **illustrative** state demand indices and placeholder training centres. Replace them with district
  skill plans and Skill India Digital / SC corporation training-partner data.
* Webhooks are unauthenticated in this build. Add Twilio signature validation and HTTPS before going live, and review
  consent and data-retention requirements (DPDP Act) for beneficiary data.
