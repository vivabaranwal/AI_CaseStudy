# CaseIQ — AI-Powered Business Case Study Generator

**Live demo:** LIVE_URL

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python)
![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-green?logo=fastapi)
![Gemini AI](https://img.shields.io/badge/Google%20Gemini-2.5%20Flash-orange?logo=google)
![ChromaDB](https://img.shields.io/badge/ChromaDB-Vector%20Store-purple)
![Deployment](https://img.shields.io/badge/Vercel%20%7C%20Render-Docker-black?logo=vercel)

> **Built for IFQM Banglore by [Viva Baranwal](https://vivabaranwal.vercel.app/)**

CaseIQ turns a short brief, your documents and web links into a structured business case study. A second AI agent
checks the draft against your sources, and you see what it found.

---

## Features

- **Multi-agent pipeline** (LangGraph): a writer, a separate citation checker, one round of fixes if serious problems
  are found, and an optional teaching note. At most 4 Gemini calls per case study.
- **"How this was checked" panel**: every step, its duration, and the problems found, changed and left open.
- **Sources**: PDF, Word, text, scans and page photos (English OCR), and up to 10 links. A small library of
  74 example cases gives the writer patterns to follow; it is never used as evidence.
- **Six citation settings**: General (no in-text citations), APA 7, APA 6, Harvard, Chicago 17 and MLA 9. Code checks
  the format, AI checks the claims.
- **Export**: Word, PDF and BibTeX, plus the teaching note as a separate Word file.

What it does not do: transcribe audio or video, keep accounts or history (cases are deleted after 24 hours,
or sooner when the free server goes to sleep), or
guarantee facts. Both the writer and the checker are AI, so check the text before you publish it.

---

## How it works

```mermaid
graph LR
    A[Vercel: static site] -->|POST /generate-case| B[FastAPI in Docker on Render]
    B --> C[retrieve: files, links, ChromaDB]
    C --> D[draft: writer agent]
    D --> E[check_citations: checker agent + style rules]
    E -->|serious problems| F[revise: once]
    E -->|none| G[teaching_note: optional]
    F --> G
    G --> H[Word, PDF, BibTeX + check report]
```

The agents use Gemini 2.5 Flash. Embeddings come from all-MiniLM-L6-v2, running on the server
with ONNX Runtime. The whole API fits in the 512 MB of a free Render service.

---

## Repository Clean Architecture

```
backend/      FastAPI app: pipeline.py (graph), generator.py (prompts), citation_checks.py (style rules),
              extraction*.py (uploads), scraper.py, retriever.py, exporter.py, jobs.py, storage.py
scripts/      Frontend logic, one file per screen
styles/       Styles, one file per screen
deploy/       nginx and start script of the API image, and the Hugging Face Space card
              (Dockerfile and render.yaml are at the root)
tests/        pytest (Gemini mocked, no network) and Node tests for the frontend
tools/        Scripts that built the example library in data/
```

---

## Run it locally

Needs Python 3.11. PDF export needs LibreOffice, and scans need Tesseract; everything else works without them.
The embedding model (about 80 MB) is downloaded on first use.

```bash
cp .env.example .env                 # add your Gemini key and delete the CORS_ORIGINS line
pip install -r requirements.txt
uvicorn backend.app:app --reload --port 8000
```

In a second terminal, then open <http://localhost:8080>:

```bash
python -m http.server 8080
```

Tests:

```bash
pip install -r requirements-dev.txt
python -m pytest
node --test tests/frontend/*.test.mjs
```

## Deploy

The API runs on Render (free) and the frontend on Vercel. See **[DEPLOY.md](DEPLOY.md)** for accounts, settings, steps, limits and security.

---

## Author & Credits

Designed and developed for **IFQM Banglore** by **[Viva Baranwal](https://vivabaranwal.vercel.app/)**.
