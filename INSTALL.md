# INSTALL — NEXORA AI

Two paths: **local development** (Windows 11 PowerShell first, then macOS/Linux) and **Docker**.
The application runs with Python 3.10+; the reference environment is 3.12.

---

## 0. What you need

| Requirement | Notes |
|---|---|
| Python 3.10+ | 3.12 recommended and what CI uses |
| An LLM API key | Groq, Gemini, OpenAI, Sarvam, OpenRouter, Together, Cerebras or Mistral. Without one the app runs but refuses to generate. |
| ~1.5 GB disk | dependencies; the optional transformer embedder adds ~2 GB |
| No GPU | generation is remote. Embeddings are CPU-only. |

---

## 1. Windows 11 — PowerShell

Open **PowerShell** in the folder where you want the project.

```powershell
# 1.1 unzip and enter the project
Expand-Archive -Path .\nexora-ai.zip -DestinationPath .
Set-Location .\nexora-ai

# 1.2 create and activate a virtual environment
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1

# 1.3 install dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r frontend\requirements.txt

# 1.4 create the configuration file
Copy-Item .env.example .env

# 1.5 generate a signing key and paste it into .env as JWT_SECRET_KEY
python -c "import secrets;print(secrets.token_urlsafe(48))"
notepad .env
```

In `.env`, set at minimum:

```ini
JWT_SECRET_KEY=<the value you just generated>
LLM_PROVIDER=groq
LLM_API_KEY=gsk_...
```

Then start both processes in **two** PowerShell windows (both with the venv activated):

```powershell
# window 1 — backend
uvicorn app.main:app --reload --port 8000

# window 2 — frontend
streamlit run frontend\app.py
```

Check it:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health | ConvertTo-Json -Depth 4
python scripts\doctor.py --test
```

Open <http://localhost:8501>. API documentation is at <http://127.0.0.1:8000/docs>.

### Windows notes

* If `Activate.ps1` is blocked, run the `Set-ExecutionPolicy` line above for the session only.
* `python` may be `py -3.12` on some installs.
* Long paths: if pip fails on path length, enable long paths in Windows settings or use a short
  project path such as `C:\dev\nexora`.
* Use PowerShell rather than cmd for the `Copy-Item` and activation commands above.

---

## 2. macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
pip install -r frontend/requirements.txt

cp .env.example .env
python -c "import secrets;print(secrets.token_urlsafe(48))"   # paste into JWT_SECRET_KEY
$EDITOR .env                                                   # add LLM_API_KEY

# terminal 1
uvicorn app.main:app --reload --port 8000
# terminal 2
streamlit run frontend/app.py
```

---

## 3. First run checklist

1. **Create an account.** The first account becomes the admin of the workspace.
2. **Configure a provider.** Settings → LLM configuration → pick the provider → paste the key →
   **Test connection**. A green result proves the key, the model and the network path.
   *Alternatively* set `LLM_API_KEY` in `.env` and restart the backend.
3. **Generate sample PDFs:** `python scripts/make_sample_pdf.py` → `samples/*.pdf`.
4. **Upload them** in Knowledge Base. Each should show `Indexed`, a page count and a chunk count.
5. **Ask** in AI Assistant: *“How many days of annual leave do employees get, and how much can be
   carried over?”* The answer should cite `employee_handbook_2026.pdf` page 3.
6. **Ask something unanswerable:** *“What is the share price of Infosys today?”* It must refuse.
7. **Draft a workflow**, then approve it in Approvals and watch the tasks appear.
8. **Run an evaluation** on the shipped dataset.

---

## 4. Database

### SQLite (default, zero setup)

```ini
DATABASE_URL=sqlite:///./nexora.db
```

Tables are created on first start. To use explicit migrations:

```bash
alembic upgrade head
```

### PostgreSQL (recommended for anything shared)

```bash
# create the database
psql -U postgres -c "CREATE DATABASE nexora;"
psql -U postgres -c "CREATE USER nexora WITH PASSWORD 'change-me';"
psql -U postgres -c "GRANT ALL PRIVILEGES ON DATABASE nexora TO nexora;"
```

```ini
DATABASE_URL=postgresql+psycopg2://nexora:change-me@localhost:5432/nexora
```

```bash
alembic upgrade head      # applies the initial schema
```

Verify which database is live: `GET /api/v1/health` → `components.database.dialect`.

---

## 5. Embeddings

| Setting | Result |
|---|---|
| `EMBEDDING_PROVIDER=auto` (default) | sentence-transformers if installed, otherwise the hashing fallback |
| `EMBEDDING_PROVIDER=hashing` | deterministic feature hashing — no download, weaker semantic recall, labelled in `/health` |
| `EMBEDDING_PROVIDER=sentence_transformers` | best local quality; needs `pip install sentence-transformers` (pulls torch) |
| `EMBEDDING_PROVIDER=openai` | cloud embeddings via any OpenAI-compatible `/embeddings` endpoint |

**Changing the embedding model invalidates the index.** The app detects this (the fingerprint is
stamped on every chunk and on the index) and Knowledge Base flags documents that need re-indexing.
Re-index them, or delete and re-upload.

---

## 6. Docker

```bash
cp .env.example .env      # set JWT_SECRET_KEY and LLM_API_KEY
docker compose up --build
```

* Backend <http://localhost:8000/docs>, frontend <http://localhost:8501>
* PostgreSQL runs in the `db` service; the backend applies migrations on start
* Uploads and the index live in the `nexora_storage` volume

Tear down: `docker compose down -v` (the `-v` also removes the volumes).

Backend only:

```bash
docker build -t nexora-backend .
docker run --rm -p 8000:8000 --env-file .env nexora-backend
```

---

## 7. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `Cannot reach the backend` in the UI | The API is not running, or `API_URL` points elsewhere. Start uvicorn; check `frontend/config.py`. |
| `No API key is configured` | Expected. Add a key in Settings or `.env`, then restart. |
| Upload fails: *no extractable text* | Scanned PDF. Install OCR: `pip install pymupdf pytesseract pillow` (plus the Tesseract binary). |
| `401` from the provider | Wrong or revoked key. Use Test connection to read the provider's own message. |
| `429` from the provider | Rate limit — wait, change model, or switch provider. |
| Citations point at the wrong page | The document was indexed with different chunk settings. Re-index it. |
| `sqlalchemy.exc.OperationalError` on Postgres | Database not reachable, or migrations not applied. Run `alembic upgrade head`. |
| Port already in use | `uvicorn ... --port 8010` and set `API_URL=http://127.0.0.1:8010/api/v1`. |
| Login works but every page is empty | You are signed in as a fresh user with no documents. Upload one. |

Full diagnosis: `python scripts/doctor.py --test`.

---

## 8. Verifying the installation

```bash
pytest -q                        # full suite, no network needed
python scripts/doctor.py --test  # config + one real provider call
python scripts/smoke.py          # end-to-end against a running backend
```

`scripts/smoke.py` registers a throwaway account, uploads the sample PDFs, asks a question and
prints the citation it received. If that prints a file name and a page number, the whole pipeline
works.

---

## 9. Deploying

See [docs/deployment.md](docs/deployment.md) for Streamlit Community Cloud, a standalone backend
behind a reverse proxy, environment reference and the production checklist.
