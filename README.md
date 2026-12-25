# 📄 InvoiceReader

> **Production-grade invoice extraction system** with self-correcting LangGraph pipeline, multi-LLM fallback, real-time streaming progress, and full role-based access control.

<p align="center">
  <a href="https://invoice.lbai.dev/">
    <img src="https://img.shields.io/badge/🚀_Live_Demo-Online-success?style=for-the-badge" alt="Live Demo" />
  </a>
  <a href="https://www.linkedin.com/in/leonardo-barretti/">
    <img src="https://img.shields.io/badge/LinkedIn-Leonardo_Barretti-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white" alt="LinkedIn" />
  </a>
  <a href="mailto:lbarretti@gmail.com">
    <img src="https://img.shields.io/badge/📧_Request_Demo_Access-Contact-orange?style=for-the-badge" alt="Email" />
  </a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=flat&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/FastAPI-0.109+-009688?style=flat&logo=fastapi&logoColor=white" />
  <img src="https://img.shields.io/badge/LangGraph-0.2+-1C3A5E?style=flat" />
  <img src="https://img.shields.io/badge/Pydantic-2.7+-E92063?style=flat&logo=pydantic&logoColor=white" />
  <img src="https://img.shields.io/badge/React-19-61DAFB?style=flat&logo=react&logoColor=black" />
  <img src="https://img.shields.io/badge/TypeScript-5.8-3178C6?style=flat&logo=typescript&logoColor=white" />
  <img src="https://img.shields.io/badge/Tailwind-4.1-06B6D4?style=flat&logo=tailwindcss&logoColor=white" />
  <img src="https://img.shields.io/badge/Vite-6-646CFF?style=flat&logo=vite&logoColor=white" />
  <img src="https://img.shields.io/badge/Google_Gemini-Primary-4285F4?style=flat&logo=google&logoColor=white" />
  <img src="https://img.shields.io/badge/OpenAI-Fallback-412991?style=flat&logo=openai&logoColor=white" />
  <img src="https://img.shields.io/badge/PostgreSQL-18-4169E1?style=flat&logo=postgresql&logoColor=white" />
  <img src="https://img.shields.io/badge/Tests-pytest-0A9EDC?style=flat&logo=pytest&logoColor=white" />
  <img src="https://img.shields.io/badge/Deploy-Hostinger_VPS-673AB7?style=flat" />
</p>

---

## 🎬 See It In Action

<p align="center">
  <img src="assets/process_inpgrogress.gif" alt="InvoiceReader live extraction pipeline" width="800" />
</p>

> Watch the LangGraph pipeline run in real time: each node streams its progress to the UI via Server-Sent Events. When the primary LLM fails, the system automatically falls back to a secondary provider — without the user noticing.

---

## 🎯 The Problem

Manual invoice processing is painful and expensive. Companies receive invoices in dozens of formats — PDFs, Word docs, plain text, scanned images — and someone has to read each one, copy the relevant fields (invoice number, date, total, vendor, line items), and paste them into spreadsheets or ERPs.

**Existing OCR tools are brittle:** they work on a specific layout, hallucinate when the format changes, have no way to validate their own output, and crash in production when the LLM provider has an outage.

## 💡 The Solution

InvoiceReader treats extraction as a **stateful, observable, self-correcting workflow** — not a single LLM call. Upload an invoice in any format and the system:

1. Routes the document to a cost-appropriate model based on complexity
2. Extracts structured fields using AI with **streaming progress events**
3. Validates the output against a strict Pydantic schema
4. **Self-corrects** failed fields with targeted retry prompts (no full re-extraction)
5. **Falls back** to a different LLM provider on quota errors or failures
6. Persists validated data to a normalized PostgreSQL schema
7. Lets users build custom column views, copy individual fields, or export to CSV

[**🌐 Try the live demo →**](https://invoice.lbai.dev/)

---

## 🧪 Want to Test the Application?

The deployed version requires authentication to prevent abuse and protect API costs. **If you'd like access to test the live application, please reach out:**

📧 **Email:** [lbarretti@gmail.com](mailto:lbarretti@gmail.com)

I'll be happy to provide you with credentials to explore the full system, including:

- Real-time streaming pipeline visualization
- Multi-format invoice extraction (PDF, DOCX, images, text)
- Customizable history view with 30+ columns
- CSV export and column-level copy operations
- Admin panel for user management

Recruiters, hiring managers, and curious developers are all welcome.

---

## ✨ Key Features

### Extraction Pipeline
- 📁 **Multi-format input** — PDF, DOCX, TXT, CSV, PNG, JPG/JPEG
- 🧠 **Multi-LLM strategy** — Gemini as primary, OpenAI as automatic fallback
- 🎯 **Cost-aware model routing** — `gemini_cheap` for simple docs, `gemini_expensive` for complex ones (images, long text)
- 🔁 **Targeted self-correction** — failed validations trigger surgical retries with field-specific prompts and document excerpts (not full re-extraction)
- ✅ **Schema-enforced output** — every AI response is validated against Pydantic models before being trusted
- 📡 **Real-time progress streaming** — Server-Sent Events (SSE) push pipeline state to the UI as each node runs

### Application Features
- 🔐 **Role-based access control** — admin/user roles checked on every endpoint
- 👥 **User management** — admin panel for creating, listing, and removing users
- 📊 **Customizable history view** — users select which of 30+ columns to display, with preferences persisted in `localStorage`
- 📤 **Flexible export** — copy by column, copy all visible data as TSV, or download CSV with proper UTF-8 BOM
- 🗑️ **Bulk operations** — multi-select and delete invoices safely with confirmation
- 🚀 **Production deploy** — running on Hostinger VPS with automated `git push` deployment

### Engineering Quality
- 🧪 **Comprehensive test suite** — pytest with fixtures, parametrized cases, and dedicated tests for schemas, nodes, graph routing, preprocessor, prompts, file processor, and security
- 📝 **Structured logging** — request-level logging middleware + named loggers per module
- 🛡️ **Security hardening** — file size limits, empty file detection, Bearer token enforcement, SQL injection protection, sign-in throttling, signed document links
- 🔧 **Type safety end-to-end** — Pydantic on the backend, TypeScript on the frontend, shared interface contracts

---

## 🏗️ Architecture

The core differentiator of this project is **how** the extraction happens — not just *that* it happens.

### Why LangGraph instead of a single LLM call?

A direct call to Gemini or GPT-4 looks like this:

```
User upload → LLM call → "Trust the output" → Save
```

This is **brittle**. If the AI hallucinates a date format, forgets a tax ID, or hits a quota error, you get garbage in your database with no way to recover.

InvoiceReader uses LangGraph to manage extraction as a **stateful, decision-driven workflow**:

```
                    ┌──────────────────────┐
                    │   Document Upload    │
                    │  (PDF/DOCX/TXT/IMG)  │
                    └──────────┬───────────┘
                               │
                    ┌──────────▼───────────┐
                    │  Preprocess Document │
                    │  (clean + complexity)│
                    └──────────┬───────────┘
                               │
                    ┌──────────▼───────────┐
                    │     Select Model     │
                    │  cheap / expensive   │
                    └──────────┬───────────┘
                               │
                    ┌──────────▼───────────┐
                    │      Extract         │ ◄────────┐
                    │   (Gemini/OpenAI)    │          │
                    └──────────┬───────────┘          │
                               │                      │
                    ┌──────────▼───────────┐          │
                    │     Validate         │          │
                    │  (Pydantic schema)   │          │
                    └──────────┬───────────┘          │
                               │                      │
                ┌──────────────┼──────────────┐       │
                │              │              │       │
        ✅ Valid         ⚠️ Field errors  ❌ API error│
                │              │              │       │
                ▼              ▼              ▼       │
         ┌──────────┐  ┌──────────────┐ ┌───────────┐ │
         │ Finalize │  │   Targeted   │ │ Fallback  │ │
         │ Success  │  │    Retry     │ │  Model    │─┘
         └──────────┘  │ (per-field)  │ │ (Gem→GPT) │
                      └──────┬───────┘ └───────────┘
                             │
                             └─► (back to Validate)
```

### Routing decisions (from `route_after_validate`)

| State                            | Decision         | Rationale                                                              |
|----------------------------------|------------------|------------------------------------------------------------------------|
| All fields valid ✅              | → finalize_success | Done. No retries needed.                                              |
| API error (429, quota, config)   | → fallback_model | Switch providers automatically — no manual intervention                |
| Field errors + retries available | → targeted_retry | Re-prompt only on failed fields with relevant document excerpt        |
| Retries exhausted, no fallback   | → fallback_model | Try a different LLM before giving up                                  |
| All paths exhausted              | → finalize_error | Fail loudly — never with bad data                                     |

This is the difference between a **demo** and a **production system**: demos trust the AI; production systems verify, retry, and gracefully degrade.

### Why targeted retry instead of full re-extraction

When validation fails on `supplier.name` and `totals.total_amount`, naive systems re-run the whole extraction. InvoiceReader extracts the **document excerpt most relevant to those failed fields** and sends a focused prompt asking only for corrections. This is faster, cheaper, and more accurate.

```python
# From backend/extraction/nodes.py
def targeted_retry_node(state: ExtractionState):
    failed_fields = state.get("failed_fields") or []
    # Find lines containing keywords from the failed field names
    relevant_lines = [
        line for line in cleaned_text.split("\n")
        if any(kw.lower() in line.lower() for kw in keywords)
    ]
    excerpt = "\n".join(relevant_lines)[:1500]
    prompt = build_targeted_retry_prompt(failed_fields, excerpt)
    # ...
```

### Why streaming progress (SSE) matters

Production AI systems need to feel **alive**, not frozen. The `/api/upload/stream` endpoint runs the LangGraph in a background thread and pushes progress events via Server-Sent Events:

```
data: {"type":"progress","step":"reading","detail":"Reading and parsing invoice file..."}
data: {"type":"progress","step":"sending_to_ai","detail":"gemini"}
data: {"type":"progress","step":"waiting_for_ai","detail":"gemini_cheap"}
data: {"type":"progress","step":"ai_failed","detail":"429 quota exceeded"}
data: {"type":"progress","step":"trying_new_ai","detail":"openai_cheap"}
data: {"type":"progress","step":"preparing_data","detail":"Structuring..."}
data: {"type":"result","data": {...full extracted invoice...}}
```

The React frontend reads this stream and animates a real-time pipeline visualization showing each step the agent take — including fallback transitions when one LLM fails. This dramatically improves perceived reliability and gives users (and developers) real-time observability into the AI's decisions.

---

## 🛠️ Tech Stack

### Backend

| Component | Technology | Why |
|-----------|------------|-----|
| Language | **Python 3.11+** | Modern type hints, async support |
| API framework | **FastAPI** | Async, auto-validation, OpenAPI docs out of the box |
| LLM orchestration | **LangGraph 0.2+** | Stateful workflows with conditional routing |
| Validation | **Pydantic 2.7+** | Runtime schema enforcement at boundaries |
| Primary LLM | **Google Gemini** | `gemini-3-flash-preview`, fast and inexpensive |
| Fallback LLM | **OpenAI** | `gpt-4o-mini` / `gpt-4o`, automatic failover |
| Document parsing | **PyPDF2, python-docx, Pillow** | Multi-format file reading |
| Testing | **pytest** | Unit + integration + E2E + security tests |

### Frontend

| Component | Technology | Why |
|-----------|------------|-----|
| Framework | **React 19** | Latest stable with concurrent features |
| Language | **TypeScript 5.8** | Strict type safety end-to-end |
| Build tool | **Vite 6** | Fast HMR, optimized production builds |
| Styling | **Tailwind CSS 4.1** | Utility-first, oxide compiler |
| Routing | **React Router 7** | Latest data-router APIs |
| HTTP | **Axios** + **fetch (SSE)** | REST + Server-Sent Events for streaming |
| State | **React Context** | Auth state and admin role propagation |
| UI primitives | **lucide-react, react-dropzone, react-hot-toast** | Icons, drag-and-drop, notifications |

### Infrastructure

| Component | Technology | Why |
|-----------|------------|-----|
| Database | **PostgreSQL 18** in Docker | Relational data, private to the containers, plain-SQL migrations |
| Auth | **bcrypt + server-side sessions** | Sign-out and user removal take effect immediately |
| Files | **Docker volume + signed links** | Original documents next to the data they belong to |
| Backups | **Daily dump of database and files** | `scripts/restore.sh` puts one back |
| Hosting | **Hostinger VPS** | Cost-effective production hosting |
| CI/CD | **Git push → auto-deploy** | Direct VPS deployment on `main` branch push |

---

## 🚀 Getting Started

### Prerequisites

- Docker with Docker Compose
- An Anthropic API key (you can enter it later in the app, under Settings)

### Run it

```bash
git clone https://github.com/leopbar/InvoiceReader.git
cd InvoiceReader
cp .env.example .env                    # set POSTGRES_PASSWORD
cp backend/.env.example backend/.env    # set SETTINGS_ENCRYPTION_KEY, ADMIN_EMAIL and ADMIN_PASSWORD
docker compose up -d --build
```

Open `http://localhost:3001` and sign in with `ADMIN_EMAIL` and `ADMIN_PASSWORD`. The first start creates the database tables and that admin; other users are created in the app, under Users.

| Service | What it does | Address |
|---------|--------------|---------|
| `frontend` | The site; passes `/api` on to the backend | `127.0.0.1:3001` |
| `backend` | The API; applies pending migrations when it starts | `127.0.0.1:8000` |
| `db` | PostgreSQL, in the `pgdata` volume | only from the other containers |
| `backup` | Daily copy of the database and the files to `./backups` | — |

If a port is taken, change it in `.env` (`BACKEND_PORT`, `FRONTEND_PORT`).

**Lost the admin password?** Set a new `ADMIN_PASSWORD` in `backend/.env` and run:

```bash
docker compose run --rm backend python -m backend.create_admin
```

### Development without Docker for the app

Postgres still runs in Docker, opened on this machine by `docker-compose.dev.yml`:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d db

python -m venv backend/venv
source backend/venv/bin/activate        # Windows: backend\venv\Scripts\activate
pip install -r backend/requirements.txt
npm install
cp frontend/.env.example frontend/.env
```

Fill in the `PG*` lines in `backend/.env`, then:

```bash
# Terminal 1 — backend
python -m backend.migrate
uvicorn backend.main:app --reload --port 8000

# Terminal 2 — frontend, at http://localhost:5173
npm run dev
```

With `ENVIRONMENT=development` the API documentation is at `http://localhost:8000/docs`.

### Database changes

Add the next numbered file to `backend/migrations` (for example `002_invoice_owner.sql`). It is applied when the backend starts, and by the deploy before the new version replaces the old one.

### Backups

The `backup` service writes `db-<date>.dump` (kept for 14 days) and `documents-<date>.tar.gz` (the 2 newest) to `./backups`. To put one back, replacing the current database:

```bash
docker compose stop backend
docker compose run --rm --no-deps --entrypoint "sh /scripts/restore.sh" backup 20261224-221024
docker compose up -d
```

On a new server, start with `docker compose up -d --wait db`, and use the same `SETTINGS_ENCRYPTION_KEY` as before: without it, the Anthropic key has to be entered again. The backups are on the same disk as the data, so also copy them somewhere else.

### Deploy

A push to `main` deploys to the VPS. The `VPS_ENV` secret on GitHub holds the variables of both `.env.example` files. If one is missing or a migration fails, the deploy stops and the previous version keeps running.

### Moving from Supabase

`backend/import_supabase.py` copies users (with their passwords), invoices, settings and files. It only reads from Supabase and can run more than once. The project must be active: a paused one is resumed in the Supabase dashboard. With `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` in `backend/.env`:

```bash
docker compose run --rm -e SUPABASE_DB_URL="postgresql://...:[YOUR-PASSWORD]@..." backend python -m backend.import_supabase
```

`SUPABASE_DB_URL` is the "Session pooler" connection string under Connect in the dashboard. Leave `[YOUR-PASSWORD]` in it: the script asks for the password. When it reports that everything was copied, remove the `SUPABASE_*` variables and delete the old project: its tables can be read with the public key.

---

## 🧪 Testing

The repository includes a comprehensive test suite covering schemas, graph logic, file processing, prompts, and security.

```bash
pip install -r backend/requirements-dev.txt -c backend/constraints.txt
python -m pytest backend/tests   # backend
npm ci && npm test               # frontend (Node 22 or newer)
```

A push to `main` is deployed only if all of them pass (`.github/workflows/deploy.yml`). Scenarios for the whole system, with the last results: [docs/test-scenarios.md](docs/test-scenarios.md).

The tests for login, permissions, migrations and saved invoices need Postgres. They create a temporary database on the server from the `PG*` variables in `backend/.env` (see "Development without Docker for the app") and drop it at the end. Without a server they are skipped.

---

## 📚 Project Structure

```
InvoiceReader/
├── backend/
│   ├── extraction/                 # LangGraph extraction pipeline
│   │   ├── graph.py                # Workflow definition + routing logic
│   │   ├── nodes.py                # Individual graph nodes
│   │   ├── state.py                # TypedDict state contract
│   │   ├── schemas.py              # Pydantic models (Invoice, etc.)
│   │   ├── llm_clients.py          # Claude client
│   │   ├── preprocessor.py         # Text cleanup + complexity heuristics
│   │   └── prompts.py              # Extraction + targeted retry prompts
│   ├── tests/                      # pytest test suite
│   ├── main.py                     # FastAPI app + endpoints
│   ├── auth.py                     # Users, passwords, sessions
│   ├── database.py                 # Postgres connection pool
│   ├── migrate.py                  # Applies migrations/, creates the first admin
│   ├── migrations/                 # Numbered SQL files
│   ├── file_processor.py           # PDF/DOCX/image/text parsing
│   ├── invoice_store.py            # Invoices, suppliers, items, addresses
│   ├── document_store.py           # Original files, page images, signed links
│   ├── settings_service.py         # AI model and API key set by an admin
│   ├── create_admin.py             # Recover access: create or reset an admin
│   ├── import_supabase.py          # One-off copy from the old Supabase project
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── pages/                  # UploadPage, HistoryPage, etc.
│   │   ├── components/             # ExtractedDataDisplay, etc.
│   │   ├── context/                # AuthContext (session + admin role)
│   │   ├── services/               # api.ts (axios + SSE), session.ts (login token)
│   │   ├── App.tsx                 # Routes + layout
│   │   └── main.tsx
│   ├── package.json
│   └── vite.config.ts
├── scripts/                        # backup.sh, restore.sh
├── assets/                         # README screenshots and GIFs
├── docker-compose.yml              # db, backend, frontend, backup
├── docker-compose.dev.yml          # Opens Postgres on this machine
├── start.sh                        # Backend without Docker
├── package.json                    # npm workspaces root
└── README.md
```

---

## 🔐 Security Considerations

This project applies several production security practices:

- **Login required on every endpoint** except sign-in, health and signed document links; a test fails if a new endpoint forgets it
- **Admin-only endpoints** check the role in the database on every request
- **Passwords** are stored as bcrypt hashes, and session tokens only as SHA-256; a session ends after 7 days without use
- **Sign-in throttling** — 10 wrong passwords for an email from one address pause it for 15 minutes
- **Document links** are signed and expire after an hour
- **PostgreSQL has no public port**; only the other containers reach it
- **The Anthropic key** saved by an admin is encrypted in the database
- **File size limit** (10 MB) and empty-file rejection on upload
- **CORS allowlist** configurable via env var (no `*` in production with credentials)
- **Bearer token format enforced** — rejects Basic auth and missing headers
- **Cannot delete yourself** — admin user deletion guard
- **Production mode disables `/docs` and `/redoc`** to reduce attack surface
- **No credentials in source code** — all secrets loaded from `.env` files (never committed)

> ⚠️ **Shared invoices:** every signed-in user can see and delete all invoices. Per-user access is on the roadmap.

---

## 🛣️ Roadmap

- [ ] Per-user access to invoices (today every signed-in user sees all of them)
- [ ] Langfuse integration for full LLM observability and cost tracking
- [ ] Quality metrics dashboard (per-field accuracy, retry rate, fallback frequency)
- [ ] Batch upload with parallel pipeline execution
- [ ] Golden invoice dataset + automated regression suite
- [ ] Multi-language invoice support (currently English-optimized)
- [ ] Webhook integration for ERP/accounting systems
- [ ] Confidence scores per extracted field (not just pass/fail)

---

## 🤔 What I Learned Building This

A few specific takeaways from building a real production AI system:

- **Pydantic at the boundary is the cheapest insurance.** Every malformed LLM response caught is a bug that never reached the database.
- **State machines beat chains for non-trivial AI flows.** LangGraph's conditional edges make retry and fallback logic explicit and debuggable; the equivalent in plain LangChain becomes a maze of nested `if`s.
- **Targeted retries are an order of magnitude cheaper than full re-extraction.** Sending only the failed fields + relevant document excerpt back to the LLM costs a fraction of running the full prompt again.
- **Multi-provider strategies aren't premature optimization.** Both Gemini and OpenAI had outages during development. Auto-fallback turned downtime into a transparent recovery — users never noticed.
- **Streaming progress changes UX dramatically.** The same pipeline feels twice as fast when users can *see* it working, even if total latency is identical.
- **Type safety end-to-end pays for itself.** Pydantic on the server + TypeScript on the client meant zero "field doesn't exist" bugs in production.

---

## 👤 About the Author

**Leonardo Barretti**

Building production AI systems with Python, focusing on robust LLM integration, agentic workflows, and clean engineering practices.

- 💼 **LinkedIn:** [linkedin.com/in/leonardo-barretti](https://www.linkedin.com/in/leonardo-barretti/)
- 📧 **Email:** [lbarretti@gmail.com](mailto:lbarretti@gmail.com)
- 🐙 **GitHub:** [@leopbar](https://github.com/leopbar)

> 💬 **Want to test the live application or discuss the architecture?** Feel free to email me at [lbarretti@gmail.com](mailto:lbarretti@gmail.com) — I'm always happy to chat about LLM engineering, agentic workflows, or interesting opportunities.

---

## 📄 License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.

---

<p align="center">
  <em>If this project taught you something or sparked an idea, consider giving it a ⭐ — it helps other developers discover it.</em>
</p>
