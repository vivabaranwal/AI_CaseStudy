# Deploying CaseIQ

## 1. Architecture

1. **Frontend**: static HTML/JS on Vercel. A small build step writes the API address into the page.
2. **API**: one Docker container on a Hugging Face Space: nginx (port 7860) in front of FastAPI.
3. **Pipeline**: a LangGraph graph: `retrieve → draft → check_citations → revise (only if needed) → teaching_note`.
4. **AI**: Gemini, at most 4 calls per case study. Embeddings (MiniLM) and OCR (Tesseract) run inside the container.
5. **Storage**: no database. Each case has its own folder under a random id, deleted after 24 hours.

## 2. Accounts to create

| Account | Used for |
| --- | --- |
| [Google AI Studio](https://aistudio.google.com) | the Gemini API key |
| [Hugging Face](https://huggingface.co/join) | hosting the API |
| [Vercel](https://vercel.com/signup) (Hobby) | hosting the frontend |
| GitHub (you have it) | deploying the API on every push to `main` |

> **Check this first.** Since mid-2026, users on the Hugging Face forum report that new *Docker* Spaces on free
> hardware ask for a paid plan (PRO). I could not confirm it for your account. Do step B below before anything
> else: if "Docker" is marked *Paid*, don't pay; see [If Hugging Face asks for a paid plan](#if-hugging-face-asks-for-a-paid-plan).

## 3. Settings per service

**Hugging Face Space** (Space → Settings → Variables and secrets)

| Name | Kind | Value |
| --- | --- | --- |
| `GEMINI_API_KEY` | Secret, required | from <https://aistudio.google.com/apikey> |
| `CORS_ORIGINS` | Variable, required | your Vercel address, e.g. `https://caseiq.vercel.app` (no slash at the end) |
| `CORS_ORIGIN_REGEX` | Variable, optional | allows Vercel previews: `^https://ai-case-study-[a-z0-9-]+-vivabaranwals-projects\.vercel\.app$` |
| `GEMINI_MODEL` | Variable, optional | default `gemini-2.5-flash` |

Everything else in `.env.example` has a working default.

**Vercel** (Project → Settings → Environment Variables)

| Name | Value |
| --- | --- |
| `CASEIQ_API_URL` | the Space's direct address, e.g. `https://vivabaranwal-caseiq-api.hf.space` |

**GitHub** (repository → Settings → Secrets and variables → Actions)

| Name | Value |
| --- | --- |
| `HF_TOKEN` | a token with **write** access to the Space, from <https://huggingface.co/settings/tokens> |
| `HF_SPACE_ID` | `owner/space`, e.g. `vivabaranwal/caseiq-api` |

## 4. Deploy, step by step

**A. Gemini key.** Open <https://aistudio.google.com/apikey> → *Create API key* → copy it.

**B. Create the Space.** Open <https://huggingface.co/new-space>.
1. Name: `caseiq-api`. SDK: **Docker** → *Blank*. Hardware: **CPU basic (free)**. Visibility: **Public**
   (a private Space refuses calls from the website).
2. *Create Space*. Then Settings → *Variables and secrets* → add `GEMINI_API_KEY` as a **secret**.

**C. Connect GitHub to the Space.** Create a write token on Hugging Face, then add `HF_TOKEN` and `HF_SPACE_ID`
as GitHub Actions secrets.

**D. Merge the pull request** into `main`. GitHub → Actions → *Deploy API to Hugging Face Space* should turn green.
The Space then builds its image; the first build takes a while. Wait until the Space says **Running**.
(Merged before adding the secrets? Add them, then Actions → that workflow → *Run workflow*.)

**E. Set up Vercel.** Two projects are already linked to this repository: `ai-case-study` and `ai-case-study-6xtq`.
Use the first; you can disconnect the second, which only builds the same site twice.
1. `ai-case-study` → Settings → Environment Variables → add `CASEIQ_API_URL` for Production and Preview.
2. Settings → Build and Deployment: leave every override off; the settings come from `vercel.json`.
3. Deployments → latest *Production* one → ⋯ → *Redeploy* (a variable only applies to new builds).
4. Copy the production address under *Domains*.

Starting fresh instead? <https://vercel.com/new> → import `AI_CaseStudy` → add the variable → *Deploy*.

**F. Let the site call the API.** Space → Settings → add the variable `CORS_ORIGINS` with the site address.
The Space restarts by itself.

**G.** Put the site address in `README.md` in place of `LIVE_URL`.

### If Hugging Face asks for a paid plan

The image is plain Docker and runs anywhere with about 2 GB of memory or more. A free route without a card is your
own computer with a tunnel:

```bash
docker build -t caseiq-api .
docker run --rm -p 7860:7860 -e GEMINI_API_KEY=... -e CORS_ORIGINS=https://your-site.vercel.app caseiq-api
cloudflared tunnel --url http://localhost:7860     # prints an https address
```

Set `CASEIQ_API_URL` to that address, add it to `connect-src` in `vercel.json` next to `https://*.hf.space`, and
redeploy. It works only while the computer is on, and the address changes on each start.

## 5. Check that it works

- `https://OWNER-SPACE.hf.space/health` → `"status":"ok"`, `"ready":true`, and every entry under `checks` is `true`
  (`case_library` needs a moment after a start).
- Your Vercel address → the landing page, with no banner at the top.

Smoke test:
1. *Start generating* → *Try a sample company* → click through to *Begin Generation*.
2. Wait for the review screen and read the **How this was checked** panel.
3. *View Export Options* → download Word, PDF, citations (.bib) and the teaching note.

If something is off: a "not connected" banner means `CASEIQ_API_URL` is missing (set it, then redeploy). "The server
could not be reached" while `/health` works means `CORS_ORIGINS` does not match the site address exactly.

## 6. Decisions

- **Render was dropped** and `render.yaml` deleted: its plan was paid, and the free one has 512 MB, too little for
  torch, the embedding model and LibreOffice.
- **Generation runs in the background.** `POST /generate-case` returns a `case_id`; the page polls
  `GET /cases/{case_id}`. The Word file still arrives as base64, in that result.
- **The 4-call limit includes retries.** A temporary Gemini outage is retried once, only if that fits the limit.
- **If a later agent fails, the case study is kept** and the panel says which check did not run.
- **"Changed" in the panel means what code can confirm**: the flagged wording is gone, a citation was added, or the
  format rule now passes. It does not prove the new sentence is true.
- **The case library is for structure, not evidence.** Most of its 74 entries are AI-made variations and 20 are
  unfilled templates. Templates are skipped, and the agents are told never to cite the library.
- **If `gemini-2.5-flash` is retired**, the API switches to Google's `gemini-flash-latest`. Reports about its
  shutdown date conflict.
- **PDFs are limited to 30 pages** (`MAX_PDF_PAGES`). For annual reports, upload the relevant pages.
- **Scans and page photos** are read with Tesseract, in English, up to 10 scanned pages per PDF.
- **nginx inside the container** gives a request size limit in front of Python.
- **Icons are served from this repository** instead of a CDN, so no third-party script runs on the page.
- **Fake numbers were removed** from the site ("95%+ fact accuracy", a scripted log, a made-up confidence score),
  and the sample brief now states public facts.
- **Audio and video are still not transcribed**; the page says so and does not send them.

## 7. Free-tier limits

- **Hugging Face**: a free Space sleeps after about 48 hours without visitors. The next visitor sees "Waking up the
  server" until it has started. Files and running jobs are lost on a restart; the page then says so.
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
| Other people's cases | 128-bit random ids; no listing; deleted after 24 hours |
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
  `orjson` and `pillow` (no fixed release yet), `setuptools` (held back by torch; only matters when building packages).
