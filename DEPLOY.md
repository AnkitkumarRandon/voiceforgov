# Deploying Aajeevika Saathi

Phones only allow the microphone on **HTTPS** pages, so the app needs an https:// address before a live demo.

| | Option A - tunnel from your laptop | Option B - Render.com |
|---|---|---|
| Cost | Free, no account (Cloudflare) | Free plan |
| HTTPS | Yes | Yes |
| Data | Your local database, SIDH centres and jobs | **Reset on every deploy/restart** (free plan has no disk) |
| Availability | Only while your laptop runs | Always (sleeps after ~15 min idle, ~30 s to wake) |
| Best for | Demo day | A link judges can open anytime |

---

## Option A - HTTPS tunnel from your Mac (5 minutes)

1. Start the app as usual:
   ```bash
   cd ~/Desktop/xxyz/voiceforgov && source .venv/bin/activate
   uvicorn app.main:app --reload
   ```
2. In a **second terminal**, install and start a Cloudflare quick tunnel (free, no account):
   ```bash
   brew install cloudflared
   cloudflared tunnel --url http://localhost:8000
   ```
   It prints a link like `https://random-words.trycloudflare.com`. Open it on any phone and the mic works.
   *(ngrok works too: `brew install ngrok`, `ngrok http 8000`; it needs a free account.)*
3. For IVR/WhatsApp, put that link in `.env` as `PUBLIC_BASE_URL=https://random-words.trycloudflare.com` and restart uvicorn.
   The link changes every time you restart cloudflared, so update it (and Twilio) each time.

---

## Option B - Render.com (public link)

1. Push the code to GitHub (already done: branch `claude/adoring-turing-yyucto`).
   Merge it into `main`, or choose this branch in step 3.
2. Sign up at https://render.com with GitHub.
3. **New + → Blueprint →** pick the `voiceforgov` repo. Render reads `render.yaml` and creates the service.
4. When asked for environment values:
   * `GEMINI_API_KEYS`: your keys, comma-separated
   * `PUBLIC_BASE_URL`: leave empty for now
   * Twilio values: leave empty for now (see below)
   * `ADMIN_TOKEN` is **generated automatically**. Find it under the service → *Environment*. That is your admin password.
5. Wait for the build (~3-5 min). Your app is at `https://aajeevika-saathi.onrender.com` (or similar).
6. Set `PUBLIC_BASE_URL` to that address (Environment → edit → Save; Render redeploys).

Notes
* Free services sleep when idle; open the link a minute before presenting.
* The SQLite database lives in `/tmp` and is **wiped on each deploy/restart**. Re-add demo data ("Add demo data" in admin) and job openings after a deploy.
  The SIDH centres and PMKVY data are in the repo, so they are always there.
* The app **refuses to start** with `APP_ENV=production` and a weak/default `ADMIN_TOKEN`. That is intended.

---

## IVR demo with a free Twilio trial

Trial accounts can call only **verified** numbers, which is enough to demo on your own and your teammates' phones.

1. Sign up at https://www.twilio.com/try-twilio (free trial credit) and **verify your mobile number**
   (Console → Phone Numbers → Verified Caller IDs → add each demo phone).
2. Console → Phone Numbers → **Buy a number** → a US number with *Voice* (free on trial).
3. Add to `.env` (Option A) or Render Environment (Option B):
   ```
   TWILIO_ACCOUNT_SID=ACxxxxxxxx
   TWILIO_AUTH_TOKEN=xxxxxxxx
   TWILIO_VOICE_FROM=+1XXXXXXXXXX        # the Twilio number
   PUBLIC_BASE_URL=https://your-https-address
   ```
4. **Outbound demo (recommended from India):** open `/admin`, type your mobile in **📞 Call me** and press it.
   Your phone rings. Choose a language with the keypad and answer by keypad or voice, as a feature-phone user would.
5. *Optional inbound:* Console → your number → Voice → "A call comes in" → **Webhook** `https://your-https-address/ivr/voice` (HTTP POST).
   Calling a US number from India is an international call on your phone bill, so prefer step 4.

Trial calls start with a short "trial account" message from Twilio. Upgrading removes it.
For a real rollout, an Indian virtual number (Twilio needs regulatory documents; Exotel/Knowlarity are local options) replaces the US number.

## WhatsApp demo (Twilio sandbox, free)

1. Console → Messaging → **Try it out → Send a WhatsApp message**. Send the shown `join <code>` from your WhatsApp to the sandbox number.
2. In the sandbox settings set **"When a message comes in"** to `https://your-https-address/whatsapp/webhook` (POST).
3. Send "hi" to the sandbox number: pick a language and answer with option numbers or text.
   People can also answer with **voice notes**; Gemini (or Sarvam, if `SARVAM_API_KEY` is set) turns them into text.
4. **Saathi answers with voice notes** when `PUBLIC_BASE_URL` is set. Each reply is spoken in the person's language,
   followed by the option numbers as text to tap. The voice note is part of the webhook reply, so it also works on
   Twilio trial accounts (which may not send media through the REST API).
   Speech uses Sarvam (`SARVAM_API_KEY`, recommended: 1-3 s) or Gemini TTS (often too slow for Twilio's 15 s limit).
   If the audio is not ready in time (`VOICE_WAIT_SECONDS`, default 13) the reply is text; the audio is cached, so that
   question is spoken next time. With Sarvam, the fixed questions of a language are prepared in the
   background as soon as someone picks it, so later replies only need the short changing part. `WHATSAPP_REPLY_MODE=voice+text` also sends the full text, `text` turns voice off.

## Security when public
* Twilio webhooks are **signature-checked** whenever `TWILIO_AUTH_TOKEN` is set. `PUBLIC_BASE_URL` must be exactly the address Twilio calls, or requests are rejected with 403.
* Keep `.env` out of git (it is in `.gitignore`). Never paste tokens into chats or screenshots.
* The admin token is the only admin login; change it if it is ever shared.
