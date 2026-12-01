# AI Story Studio

Turns a story idea into a structured, scene-by-scene story with Gemini, and (in later
phases) into a finished vertical video that can be published to YouTube, Facebook and
Instagram. Built incrementally; this repository is at the end of **Phase 1**.

## Status

| Phase | Scope | State |
|---|---|---|
| 1 | Setup, config, Gemini story generation, structured JSON, scene breakdown, story library | **Done** |
| 2 | Character references, visual generation + image fallback, voice, subtitles | Not started |
| 3 | FFmpeg assembly, thumbnails, preview, quality checks | Not started |
| 4 | YouTube / Facebook / Instagram publishing | Not started |
| 5 | Scheduling, analytics, job recovery, cost management | Not started |

Pages for unbuilt phases say so on screen; nothing is simulated.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate   # Python 3.11+ (developed on 3.13)
pip install -r requirements.txt
cp .env.example .env                                  # then put your GEMINI_API_KEY in .env
streamlit run app.py
pytest                                                # unit + UI smoke tests, no network
```

Get an API key at <https://aistudio.google.com/apikey>. A Google AI Pro subscription does
not automatically include API quota; check your real limits in Google AI Studio. The model
is configurable (`GEMINI_MODEL` in `.env`, or Settings page).

## What Phase 1 does

- **Create Story**: idea, category, language (Hindi / English / Marathi / Hinglish / other),
  duration, audience, styles, platforms. Gemini returns JSON validated by Pydantic
  (title, hook, characters, scenes with narration/dialogue/camera/lighting/image prompt/
  sound effects/transition, twist, description, hashtags, thumbnail prompt). Invalid output
  is retried with the validation error; repeated failure is reported, not hidden.
- **Story Library**: search/filter, view all fields, regenerate one scene (with optional
  instruction) or the whole story, retry failed generations, export JSON, delete.
- **Job tracking**: each generation is a job in SQLite; a second job for the same story is
  blocked, and failures keep their error message.
- **Duplicate warning**: a near-identical request is flagged before it spends an API call.
- **Dashboard / API Connections / Settings**: real counts, Gemini key status (masked),
  explicit "Test connection" button (uses one request).

## Design decisions

- Secrets only in `.env`; the settings table refuses keys that look like secrets.
- No automatic fallback to other models or paid services. A 429 is reported as-is.
- The "Gemini requests today" counter is local to this app, not the official quota.
- `script` is derived from scene narrations so it can never disagree with the scenes.
- Visual prompts are English even for Hindi/Marathi stories (image models need it);
  narration, dialogue, title, description and hashtags use the chosen language.
- Character consistency in Phase 1 is prompt-level only (descriptions copied into each
  scene prompt). Image models cannot guarantee identical characters.

## Known limits

- Live Gemini calls have not been exercised in development (no API key in the build
  environment); the service is tested against a stub. Your first real generation is the
  first live test of `services/gemini_service.py`, including Gemini's structured-output
  handling for the schema in `database/models.py`.
- Phase 2 needs a decision on visual generation (see below).

## Next: Phase 2 questions

Google Flow has no public API that I can verify, so Phase 2 will only use image/video
APIs I can confirm are officially available with usable free quota, plus local/uploaded
images as the fallback.

## Phase 2 capabilities

This repo now includes the start of the media-generation layer without moving to paid services:

- Character reference manager: story character descriptions are reused in scene prompts and can be associated with local reference images.
- Local image fallback: uploaded scene images are saved under `storage/images/story_<id>/` and linked to the story scene DB records.
- Narration generation: Edge TTS is supported for Hindi, English and Marathi with voice selection where available.
- Subtitle generation: SRT files are generated from scene narration; timings are computed and stored locally.
- Video Studio UI: scene list with image upload controls, generation buttons, subtitles, supported voices and preview actions.

Important constraints:

- No paid fallback is silently introduced.
- If a free image API is unavailable, the app keeps working with uploaded images and documented prompts only.
- All generated media assets remain on disk under the project `storage/` directory.
- Errors are surfaced in the UI and database, never hidden.

## Setup for Phase 2

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Fill in GEMINI_API_KEY if you want Gemini-assisted prompt expansion.
# Install Edge TTS if you want local narration generation.
#   pip install edge-tts
#   or use the CLI if already installed on your machine.
streamlit run app.py
pytest -q
```

## .env keys for Phase 2

```dotenv
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.8-flash
APP_TIMEZONE=Asia/Kolkata
LOG_LEVEL=INFO
```

The app reads secrets from `.env` only; no API keys are stored in SQLite.

## Licensing and quotas

- Gemini: follow the quota and model availability from Google AI Studio. The app throws a clear error on quota exhaustion and does not silently switch providers.
- Edge TTS: use the official Microsoft Edge voices and follow the speech licensing guidance for the selected voice and locale.
- Image-generation APIs: only documented free-tier or officially available APIs are used; if none are available, local upload is the supported fallback.
