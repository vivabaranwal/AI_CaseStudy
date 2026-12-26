# Deploying CaseIQ

## 1. Architecture

1. **Frontend**: static HTML/JS on Vercel. A small build step writes the API address into the page.
2. **API**: one Docker container on a Render free web service: nginx (on `$PORT`) in front of FastAPI. The same
   image also runs on a Hugging Face Space (port 7860) or any Docker host.
3. **Pipeline**: a LangGraph graph: `retrieve → draft → check_citations → revise (only if needed) → teaching_note`.
4. **AI**: Gemini, at most 4 calls per case study. Embeddings (MiniLM on ONNX Runtime), OCR (Tesseract) and PDF export
   (LibreOffice) run inside the container, within 512 MB.
5. **Storage**: no database. Each case has its own folder under a random id, deleted after 24 hours or when
   the server restarts.

## 2. Accounts to create

| Account | Used for |
| --- | --- |
| [Google AI Studio](https://aistudio.google.com) | the Gemini API key |
| [Render](https://dashboard.render.com/register) (Hobby, free) | hosting the API |
| [Vercel](https://vercel.com/signup) (Hobby) | hosting the frontend |
| GitHub (you have it) | Render and Vercel deploy from it on every push to `main` |

Everything here is meant to be free, without a card. Render advertises its free services that way; if it asks you for
a card anyway, don't add one, and use the [tunnel](#your-own-computer-with-a-tunnel) instead.

## 3. Settings per service

**Render** (the Blueprint form asks for the first three; later: caseiq-api → Environment)

| Name | Needed? | Value |
| --- | --- | --- |
| `GEMINI_API_KEY` | required | from <https://aistudio.google.com/apikey> |
| `CORS_ORIGINS` | required | your Vercel address, e.g. `https://caseiq.vercel.app` (no slash at the end) |
| `CORS_ORIGIN_REGEX` | optional | allows Vercel previews: `^https://ai-case-study-[a-z0-9-]+-vivabaranwals-projects\.vercel\.app$` |
| `GEMINI_MODEL` | optional | default `gemini-3.5-flash-lite` |
| `GEMINI_FALLBACK_MODELS` | optional | comma-separated, tried in order; default `gemini-3.5-flash,gemini-flash-latest` |

Render sets `PORT` itself. Everything else in `.env.example` has a working default.

**Vercel** (Project → Settings → Environment Variables)

| Name | Value |
| --- | --- |
| `CASEIQ_API_URL` | the Render address, e.g. `https://caseiq-api.onrender.com` (no slash at the end) |

## 4. Deploy, step by step

**A. Gemini key.** Open <https://aistudio.google.com/apikey> → *Create API key* → copy it.

**B. Find the site address.** Vercel → `ai-case-study` → *Domains* → copy the production address.

**C. Create the API on Render.**
1. <https://dashboard.render.com> → *New* → **Blueprint** → connect GitHub → choose `AI_CaseStudy`. Render reads
   `render.yaml` from `main`, so merge the pull request first.
2. Fill in `GEMINI_API_KEY` and `CORS_ORIGINS` (the address from step B). For `CORS_ORIGIN_REGEX`, paste the pattern
   from section 3; if you leave it empty, preview sites cannot call the API.
3. Check that the plan says **Free**, then apply. The first build takes several minutes. Wait for **Live**.
4. Copy the `https://….onrender.com` address at the top of the service page.

**D. Connect Vercel.** Two projects are linked to this repository: `ai-case-study` and `ai-case-study-6xtq`. Use the
first; you can disconnect the second, which only builds the same site twice.
1. `ai-case-study` → Settings → Environment Variables → set `CASEIQ_API_URL` to the Render address, for Production
   and Preview.
2. Settings → Build and Deployment: leave every override off; the settings come from `vercel.json`.
3. Deployments → latest *Production* one → ⋯ → **Redeploy** (a variable only applies to new builds).

**E.** Put the site address in `README.md` in place of `LIVE_URL`.

From then on, Render rebuilds on every push to `main` that changes the API, and Vercel on every push.

### Alternative: Hugging Face Space

**Free accounts cannot create Docker Spaces now**: on the new-Space page, Docker is marked *Paid* and the free CPU
hardware is greyed out. This route is kept in case that changes, or if you have a paid plan.

1. <https://huggingface.co/new-space> → name `caseiq-api`, SDK **Docker** → *Blank*, visibility **Public**.
2. Space → Settings → *Variables and secrets*: `GEMINI_API_KEY` as a secret, `CORS_ORIGINS` and optionally
   `CORS_ORIGIN_REGEX` as variables.
3. GitHub → Settings → Secrets and variables → Actions: `HF_TOKEN` (a write token from
   <https://huggingface.co/settings/tokens>) and `HF_SPACE_ID` (`owner/space`).
4. Actions → *Deploy API to Hugging Face Space* → *Run workflow*. Without these secrets the workflow skips itself.
5. Set `CASEIQ_API_URL` in Vercel to `https://OWNER-SPACE.hf.space` and redeploy.

### Your own computer with a tunnel

```bash
docker build -t caseiq-api .
docker run --rm -m 512m -p 7860:7860 -e GEMINI_API_KEY=... -e CORS_ORIGINS=https://your-site.vercel.app caseiq-api
cloudflared tunnel --url http://localhost:7860     # prints an https address
```

Set `CASEIQ_API_URL` to that address, add it to `connect-src` in `vercel.json`, and redeploy. It works only while the
computer is on, and the address changes on each start.

## 5. Check that it works

- `https://YOUR-SERVICE.onrender.com/health` → `"status":"ok"`, `"ready":true`, and every entry under `checks` is `true`
  (`case_library` needs about 10 seconds more after a start).
- Your Vercel address → the landing page, with no banner at the top.

Smoke test:
1. *Start generating* → *Try a sample company* → click through to *Begin Generation*.
2. Wait for the review screen and read the **How this was checked** panel.
3. *View Export Options* → download Word, PDF, citations (.bib) and the teaching note.

If something is off: a "not connected" banner means `CASEIQ_API_URL` is missing (set it, then redeploy). "The server
could not be reached" while `/health` works means `CORS_ORIGINS` does not match the site address exactly.
"The server is not responding" after 90 seconds: open Render → caseiq-api → *Logs*.

## 6. Decisions

- **The API moved to Render free**, because free Hugging Face accounts can no longer create Docker Spaces.
- **torch and sentence-transformers are gone.** Chroma's own ONNX version of the same model, all-MiniLM-L6-v2,
  replaces them. fastembed was not tried: ONNX Runtime already comes with Chroma, so it would only add a package.
  Results are unchanged; see [Measurements](#9-measurements).
- **`tokenizers` is pinned to 0.23.3.** Version 1.0.0 removed a function that Chroma's embedder needs.
- **`requirements-base.txt` was merged into `requirements.txt`**; it existed only to keep torch out of the tests.
- **LibreOffice and file reading take turns** (`backend/heavy.py`), because either one next to the API uses much of
  the 512 MB. A PDF request waits up to 20 s for its turn and may run for 150 s. After that, or if it is killed for
  lack of memory, the visitor gets a 503, "PDF export is busy". Both programs are marked to be killed before the API.
- **OCR got more time** (90 s per page, 400 s per file): a scanned page takes about 27 s on 0.1 CPU. Large photos are
  shrunk before other processing, to save memory.
- **Visitors are recognised by Cloudflare's `CF-Connecting-IP` header on Render only.** Render is behind Cloudflare,
  so the usual header ends in a Cloudflare address and visitors would share one rate limit. Render does not document
  this; if the header is missing, the old rule applies.
- **The Render region is Singapore**, the closest to India. It cannot be changed after creation.
- **Render rebuilds only when API files change** (`buildFilter`), so a text change on the site does not restart it.
- **nginx.conf and start.sh moved to `deploy/`**, since both hosts use them. `deploy/hf-space/` keeps the Space card.
- **The waking-up banner gives up after 90 seconds** (it was 5 minutes).
- **Generation runs in the background.** `POST /generate-case` returns a `case_id`; the page polls
  `GET /cases/{case_id}`. The Word file still arrives as base64, in that result.
- **The 4-call limit includes retries.** A temporary Gemini outage is retried once, only if that fits the limit.
- **If a later agent fails, the case study is kept** and the panel says which check did not run.
- **"Changed" in the panel means what code can confirm**: the flagged wording is gone, a citation was added, or the
  format rule now passes. It does not prove the new sentence is true.
- **The case library is for structure, not evidence.** Most of its 74 entries are AI-made variations and 20 are
  unfilled templates. Templates are skipped, and the agents are told never to cite the library.
- **Gemini models get retired.** `gemini-2.5-flash` and `gemini-2.5-flash-lite` answered "not found" on 24 Dec 2026,
  so the default is now `gemini-3.5-flash-lite`. When a model is retired, overloaded or silent, each call moves on to
  the next model in `GEMINI_FALLBACK_MODELS`.
- **PDFs are limited to 30 pages** (`MAX_PDF_PAGES`). For annual reports, upload the relevant pages.
- **Scans and page photos** are read with Tesseract, in English, up to 10 scanned pages per PDF.
- **nginx inside the container** gives a request size limit in front of Python. It listens on `$PORT`, or 7860.
- **Icons are served from this repository** instead of a CDN, so no third-party script runs on the page.
- **Fake numbers were removed** from the site ("95%+ fact accuracy", a scripted log, a made-up confidence score),
  and the sample brief now states public facts.
- **Audio and video are still not transcribed**; the page says so and does not send them.

## 7. Free-tier limits

- **Render**: 512 MB of memory and 0.1 CPU. The service sleeps after 15 minutes without visitors; the next one sees
  "Waking up the server" for about a minute. **Sleep, restarts and deploys delete all cases and stop running jobs**, so
  download files right away; the page says so if a case is gone. 750 running hours per month are free, enough for one
  service around the clock. Render may restart free services at any time.
- **Speed**: with 0.1 CPU, a PDF takes several seconds and a scanned page about half a minute.
- **Gemini**: free limits are per project, change often, and are shown in
  [AI Studio](https://aistudio.google.com/rate-limit). One case study uses up to 4 requests. When the quota is used
  up, visitors see "AI quota busy, try again in a minute"; a used-up *daily* quota lasts until midnight Pacific time.
- **Gemini free tier and privacy**: Google may use free-tier content to improve its products. Don't upload
  confidential documents.
- **This app**: 3 case studies per minute and 20 per day per visitor (`RATE_GENERATE`), 2 at a time, 6 waiting.
- **Vercel Hobby** is for non-commercial use.

## 8. Security

**Protected**

| Risk | How |
| --- | --- |
| Leaked keys | Only environment variables. The full git history was searched and scanned with gitleaks: no real key found, nothing to rotate |
| Bad input | Typed fields with length limits; short 4xx messages; no stack traces or paths in answers |
| Abuse | Limits per visitor on every endpoint, counted before the body is read; a bounded queue; 42 MB cap in nginx, 40 MB in the app |
| Hostile files | Type checked from the content; size, page and pixel caps; parsed in a separate process with a time and memory limit and without the API key; random names on disk; uploads deleted after reading |
| Prompt injection | Untrusted text is wrapped in marked tags it cannot close, and prompts call it data. Model output never triggers tools or code, and is shown as text |
| Internal network access through links | Public addresses only, checked again on each redirect, connecting to the exact address that was checked |
| Other people's cases | 128-bit random ids; no listing; deleted after 24 hours at the latest |
| Browser attacks | Strict CSP, `nosniff`, no framing, HSTS; CORS for your site only; no cookies |
| API docs | Off unless `ENABLE_DOCS=1` |

**Knowingly not protected**

- There are no user accounts: anyone who has a case id can open that case for 24 hours.
- Limits per visitor are kept in memory (reset on restart), and someone with many addresses can use up the daily
  Gemini quota.
- Prompt injection can still influence the wording of a case study. Read it before you use it.
- CORS only restrains browsers. A script can call the API directly, within the limits.
- `style-src 'unsafe-inline'` is allowed, because the pages use inline styles.
- Known issues without a usable fix (pip-audit, December 2026): `chromadb` (its *server* mode, not used here),
  `orjson` and `pillow` (no fixed release yet).

## 9. Measurements

Taken in December 2026 with this Docker image, `docker run -m 512m` without swap, dummy settings and a mock Gemini
server. This was not Render itself, whose processors may be faster or slower.

**Memory**

| Situation | Peak, including file cache |
| --- | --- |
| Case study with teaching note, then PDF | 338 MB |
| The same with a scanned 3-page PDF (OCR) | 363 MB |
| The same with a 39-megapixel photo (OCR) | 482 MB |

The API alone uses about 245 MB. No process was killed for memory in these runs. With the limit lowered to 270 MB,
LibreOffice was killed as intended: the PDF request got the 503, and the API and the Word file kept working.

**Time with `--cpus 0.1`**: 19 s until `/health` answers, 31 s until the case library is ready, 5–6 s per PDF, 83 s for
a case study with a 3-page scan. Gemini's own time comes on top.

**Retrieval, before and after.** `python tools/test_query.py` with the old embedder (sentence-transformers) and the old
index:

```
1. corporate burnout, stress, and work-life balance at infosys
   - Infosys Ltd | Snigdha casestudy.docx
   - Infosys Ltd | Snigdha casestudy.docx
   - Infosys Ltd | Snigdha casestudy.docx
2. food delivery startup competing on discounts and logistics
   - Zomato | Zomato: Optimizing Delivery Operations in Tier 2 Cities
   - Hindustan Unilever Limited | HUL's Operational Efficiency Challenge: Bridging Grassroots and Corpor
   - Zomato | Case Study on Zomato: Operational Efficiency in a Hyper-Growth Environ
3. electric vehicle strategy at a legacy car maker
   - RiseEngineer Corporation | April 3, 2024 - Operational Efficiency at RiseEngineer
   - Uber | Uber: Navigating Operational Efficiency in a Dynamic Market
   - Zomato | ZOMATO'S CUSTOMER LOYALTY: BUILDING BRAND ADVOCACY IN A COMPETITIVE LA
4. streaming service entering the Indian market with local content
   - Netflix | Netflix in 2020 / Netflix goes to Bollywood
   - Netflix | Netflix in 2020 / Netflix goes to Bollywood
   - Netflix | Netflix in 2020 / Netflix goes to Bollywood
5. bribery, compliance and corporate governance failure
   - RiseEngineer Corporation | April 3, 2024 - Navigating Ethical Compliance and Global Expansion
   - Global Investment Fund X | Shareholder Activism and Corporate Governance: The Investor's Lens on 
   - RiseEngineer Corporation | April 3, 2024 - Employee Morale and Whistleblower Protection
```

With the ONNX embedder and the rebuilt index:

```
1. corporate burnout, stress, and work-life balance at infosys
   - Infosys Ltd | Snigdha casestudy.docx
   - Infosys Ltd | Snigdha casestudy.docx
   - Infosys Ltd | Snigdha casestudy.docx
2. food delivery startup competing on discounts and logistics
   - Zomato | Zomato: Optimizing Delivery Operations in Tier 2 Cities
   - Hindustan Unilever Limited | HUL's Operational Efficiency Challenge: Bridging Grassroots and Corpor
   - Zomato | Case Study on Zomato: Operational Efficiency in a Hyper-Growth Environ
3. electric vehicle strategy at a legacy car maker
   - RiseEngineer Corporation | April 3, 2024 - Operational Efficiency at RiseEngineer
   - Uber | Uber: Navigating Operational Efficiency in a Dynamic Market
   - Zomato | ZOMATO'S CUSTOMER LOYALTY: BUILDING BRAND ADVOCACY IN A COMPETITIVE LA
4. streaming service entering the Indian market with local content
   - Netflix | Netflix in 2020 / Netflix goes to Bollywood
   - Netflix | Netflix in 2020 / Netflix goes to Bollywood
   - Netflix | Netflix in 2020 / Netflix goes to Bollywood
5. bribery, compliance and corporate governance failure
   - RiseEngineer Corporation | April 3, 2024 - Navigating Ethical Compliance and Global Expansion
   - Global Investment Fund X | Shareholder Activism and Corporate Governance: The Investor's Lens on 
   - RiseEngineer Corporation | April 3, 2024 - Employee Morale and Whistleblower Protection
```

The two outputs are identical. All 74 stored vectors match the old ones too (cosine similarity above 0.999999).
