# Image generation without a browser — free-tier options and what is wired in

Question asked: *is there a free daily quota (~10 images) from Claude, ChatGPT or anyone else that we can
call directly, without Playwright?*

Short answer: **Claude cannot generate images at all; ChatGPT's free image quota exists only inside the app
(no API), so reaching it means browser automation again. Google's Gemini API does have a free tier for
image generation and is the same model family you already use through the web UI — so it is the natural
first provider. Cloudflare Workers AI's free tier (FLUX.1-schnell) is a second, higher-volume option with a
different look.** Both are implemented in `scripts/image_providers.py` and run before the web path.

Limits below are from my training data and **change frequently — verify on each provider's pricing/rate-limit
page before relying on a number.** The code never assumes a quota: every provider has a configurable daily cap
and falls through to the next provider, then the web path, then the library.

## Survey

| provider | free tier | direct API | free images / day (approx.) | 9:16 | visible watermark | verdict |
|---|---|---|---|---|---|---|
| **Claude (Anthropic)** | – | – | 0 | – | – | Text only; no image generation exists. |
| **OpenAI gpt-image-1 / DALL·E 3** | API: **no free tier** (≈ $0.04–0.17 per image). ChatGPT Free: a few images/day *in the app* | API yes (paid) | 0 via API | yes (1024×1536) | none (C2PA metadata) | The free app quota is only reachable through the ChatGPT UI → same Playwright bottleneck, and against ToS. Not viable for "direct". |
| **Google Gemini API (AI Studio)** — `gemini-2.5-flash-image` ("nano banana"), `gemini-2.0-flash-preview-image-generation` | **yes**, rate-limited per model per day | **yes**, REST / `google-genai` | tens per day on the free tier (varies by model; verify RPD) | 2.5: `imageConfig.aspectRatio` (code retries without it if the model rejects the field); 2.0: prompt only, then centre-crop | none visible (SynthID is invisible) | **Implemented: `gemini-api`.** Same family as your web path, so the look stays consistent; no watermark-removal loop. Default cap 10/day (`GITA_GEMINI_API_DAILY_CAP`). |
| Imagen 3 / 4 via Gemini API | no (billing required) | yes | 0 | yes | SynthID | paid only |
| **Cloudflare Workers AI** — `@cf/black-forest-labs/flux-1-schnell`, SDXL | **yes**: 10,000 neurons/day | **yes**, REST | FLUX-schnell ≈ 100+ per day within the free neurons | FLUX: square → centre-crop (loses composition); SDXL accepts width/height | none | **Implemented: `cloudflare`.** Good volume, different style (FLUX). Review a week of outputs before trusting it for Krishna iconography. |
| Together AI — `FLUX.1-schnell-Free` | historically a free rate-limited endpoint (may now require credits) | yes (OpenAI-style) | verify | width/height | none | Easy to add (~40 lines, same shape as Cloudflare). Not wired. |
| Hugging Face Inference (serverless) | small monthly free credits | yes | a handful/day; cold starts | model-dependent | none | Not worth it at this quota. |
| Pollinations.ai | free, keyless | GET URL | unspecified, rate-limited | width/height | `nologo=true` | **Implemented, opt-in only** (`GITA_IMAGE_PROVIDERS=...,pollinations`). Reliability/ToS unverified — last resort. |
| Stability AI | one-time 25 credits | yes | 0 recurring | yes | none | no |
| Bing Image Creator, Microsoft Designer, Ideogram, Leonardo, Recraft (free UI tiers) | UI yes | **no free API** | – | – | some add logos | Browser automation only → the bottleneck you want to remove. |
| Local FLUX.1-schnell / SDXL | unlimited | local | unlimited (hardware) | yes | none | Needs a GPU with ≥ 8–12 GB VRAM; ~10–30 s/image. Viable if you have the machine. |

## Does 10/day cover a run?

With the new defaults (2 angles) a verse needs **~12 prompts**: hook, stanza, 2–3 english, apply-today,
daily-life per angle. The stanza/speaker slide is served **library-first** (`GITA_LIBRARY_FIRST_SLIDES`),
and byte-identical prompts are deduped, so **≈ 10 images go to a provider** — exactly a 10/day quota. The
order is `gemini-api` (cap 10) → `cloudflare` (cap 20) → Gemini web (Playwright, sequential) → library.
Anything the quota does not cover simply continues on the web path as before; the browser is only launched
if something is left for it.

## Configuration

```bash
export GEMINI_API_KEY=...                     # AI Studio key (free tier)
export GITA_GEMINI_API_DAILY_CAP=10           # raise once you have confirmed the model's RPD
export GITA_GEMINI_IMAGE_MODEL=gemini-2.5-flash-image   # optional; falls back through the known ids

export CF_ACCOUNT_ID=... CF_API_TOKEN=...     # optional second provider
export GITA_CF_DAILY_CAP=20

export GITA_IMAGE_PROVIDERS=gemini-api,cloudflare        # order; add ",pollinations" to enable it
python3 scripts/image_providers.py                        # prints remaining quota per provider today
```

Ledger: `output/.image-quota.json`. A 429 marks the provider exhausted for the day so the run does not keep
hitting it.

## Quality notes

* Gemini API output is the same model family as the web UI; expect equivalent images, minus the visible
  sparkle. `check_watermark` still runs (cheap) — if the detector false-positives on API images, set the
  provider result to skip it.
* FLUX (Cloudflare) renders faces/hands well but has weaker adherence to iconography instructions
  (ornaments, peacock feather, flute, skin tone rules in `iconography-rules.json`). Use it for scene /
  daily-life slides first; keep Krishna/Arjuna slides on Gemini or the library.
* All API images are normalised to 1080×1920 by resize + centre-crop (`fit_to_portrait`). Square sources
  lose ~44 % of their width; prefer providers that honour 9:16.


## Routing: complex images to Gemini, scenes to Cloudflare (implemented)

```
GITA_IMAGE_ROUTING="gemini-api:speaker,stanza,context,arc,hook,english;cloudflare:daily_life,apply_today"
```
* Iconography-bearing slides (Krishna/Arjuna, scripture, battlefield, the hook and the english-slide visuals)
  are tried on **Gemini** first; modern scenes (`daily_life`, `apply_today`) on **Cloudflare** first.
* Any prompt that names a deity/character (`ICONOGRAPHY_WORDS`: krishna, arjuna, flute, peacock feather,
  chariot, kurukshetra …) is **forced to Gemini first** regardless of slide.
* A provider that is unconfigured or out of quota falls through to the next, then the Gemini web path, then
  the library. The stanza/speaker slide is still library-first.

### Cloudflare and 9:16 — what is true
* **Free, direct, no browser**: REST call with an API token; free plan = 10,000 neurons/day.
* **Native 9:16 is model-dependent.** SDXL-family models (`@cf/bytedance/stable-diffusion-xl-lightning`,
  `@cf/stabilityai/stable-diffusion-xl-base-1.0`, `@cf/lykon/dreamshaper-8-lcm`) accept `width`/`height` and
  render portrait natively — the provider asks for **896×1600** (≈ 9:16, multiples of 64, inside SDXL's
  comfortable range) and upscales to 1080×1920 with a negligible crop. **`flux-1-schnell` documents only
  `prompt` + `steps`**; the provider still sends dimensions and, if the API rejects them, falls back to square
  and centre-crops (loses ~44 % of the width). That is why the default model is **SDXL-lightning**, not FLUX.
  Override with `GITA_CF_IMAGE_MODEL` and compare a day of outputs.
* SDXL models also accept `negative_prompt` — used to suppress text, logos, extra fingers, deformed faces.
