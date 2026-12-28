# TimotiveGo Hybrid RAG Assistant

A standalone Django-based retrieval-augmented generation (RAG) portfolio demo designed for Hong Kong and Traditional Chinese knowledge bases. It supports PDF/DOCX document ingestion, semantic chunk retrieval, Server-Sent Events (SSE) streaming, citation display, and local/cloud model routing with security-hardened defaults.

一個獨立的 Django 檢索增強生成（RAG）技術展示應用，專為香港及繁體中文知識庫而設。支援 PDF／DOCX 文件匯入、語意分塊檢索、串流回答（SSE）、引用來源顯示，以及具備安全預設值的本機／雲端模型路由架構。

> **Standalone Portfolio Demo / 獨立技術展示聲明：** This repository is a clean, standalone architecture demo maintained separately from private development and commercial builds. No proprietary datasets, real personal data, or API credentials are included.
>
> 本儲存庫為獨立公開的架構示範版本，與私人開發及商業版本完全分開，亦不包含任何商業機密、真實個人資料或 API 金鑰。

## Features

- Upload text-based PDF or DOCX documents and extract their text.
- Split documents into overlapping paragraph-aware chunks and generate embeddings.
- Store documents, chunks, embeddings, chat sessions, and citations in SQLite by default (with environment-based PostgreSQL switching).
- Ask questions in English or Hong Kong Traditional Chinese.
- Expand queries with an LLM into formal written-language and Cantonese synonym variants.
- Search with the original question plus up to three expanded queries.
- Log expanded queries and retrieved chunk diagnostics to the Django server console.
- Stream assistant responses with Server-Sent Events (SSE).
- Route matched sensitive documents to a local Ollama-compatible LLM.
- Configure an Ollama-compatible local endpoint and an OpenRouter-compatible cloud endpoint independently for chat and embeddings.
- Render streamed Markdown responses in the browser.
- Fail-closed Django configuration defaults (`DEBUG=False`, required `SECRET_KEY`, explicit `ALLOWED_HOSTS`, explicit CORS/CSRF allowlists, and optional HTTPS security flags).
- Inspect documents and chat history through Django Admin or JSON APIs.

## Tech Stack

- Python 3.11+
- Django 5.2 (`Django>=5.2,<6.0`)
- `django-cors-headers` for explicit cross-origin API access
- SQLite with `JSONField` embeddings (default), plus environment-switched PostgreSQL configuration
- OpenAI-compatible Python client (`openai>=3.65,<4.0`)
- Ollama for local chat and embedding models
- OpenRouter for cloud chat and embedding models
- `pypdf` and `python-docx` for document parsing
- `python-dotenv` for environment configuration
- `marked.js` for Markdown rendering in the browser

> **Prototype storage note:** By default, `DB_ENGINE=sqlite` stores data in `db.sqlite3` and embedding vectors as JSON arrays. `psycopg[binary]` and `pgvector` are listed in `requirements.txt` and PostgreSQL connection switching is wired via `DB_ENGINE=postgresql`, though the default models currently use `JSONField` rather than `VectorField`.

## Project Structure

```text
timotivego-hybrid-rag/
├── .env.example                 # Safe configuration template
├── .gitignore
├── README.md
├── requirements.txt             # Direct dependencies with bounded versions
└── rag_project/
    ├── manage.py
    ├── rag_app/
    │   ├── admin.py
    │   ├── apps.py
    │   ├── migrations/
    │   ├── models.py            # Documents, chunks, sessions, and messages
    │   ├── parsers.py           # PDF and DOCX text extraction
    │   ├── providers.py         # Ollama / OpenRouter provider wrapper
    │   ├── rag_service.py       # Chunking, retrieval, and routing
    │   ├── serializers.py
    │   ├── static/images/logo.png
    │   ├── templates/rag_app/index.html
    │   ├── tests.py
    │   ├── urls.py
    │   └── views.py             # Web UI and JSON/SSE APIs
    └── rag_project/
        ├── asgi.py
        ├── settings.py          # Fail-closed security & routing settings
        ├── urls.py
        └── wsgi.py
```

Local runtime artifacts such as `.env`, `.venv/`, `db.sqlite3`, `media/`, and local sample document folders are excluded via `.gitignore`.

## Prerequisites

1. Python 3.11 or newer.
2. Ollama running at `http://127.0.0.1:11434`, with the configured local chat and embedding models.
3. An OpenRouter API key only when using a cloud chat or embedding model.

Pull example local models:

```powershell
ollama pull qwen2.5:7b
ollama pull nomic-embed-text
ollama serve
```

## Installation

Clone the repository and create a virtual environment from the repository root:

```powershell
git clone [https://github.com/timleunghk/timotivego-hybrid-rag.git](https://github.com/timleunghk/timotivego-hybrid-rag.git)
cd timotivego-hybrid-rag
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Copy `.env.example` to `.env` in the repository root and edit the values as needed:

```powershell
Copy-Item .env.example .env
```

*(In Windows CMD, use `copy .env.example .env`.)*

Because `settings.py` fails closed when `DJANGO_DEBUG=False`, make sure `.env` exists before running any `manage.py` command. For local development, `.env.example` sets `DJANGO_DEBUG=True`. For production or non-debug runs, set `DJANGO_DEBUG=False` and generate a strong `DJANGO_SECRET_KEY`:

```powershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Save `.env` in UTF-8. Set `LLM_MODE=local` to use Ollama for all chat requests regardless of document sensitivity. Leave `CLOUD_API_KEY` blank if running purely locally.

> **Embedding dimension note:** `nomic-embed-text` outputs 768-dimensional vectors (`EMBEDDING_DIM=768`). Cloud models such as `text-embedding-3-small` default to 1536 dimensions unless explicitly resized; keep query and stored document embeddings on the same model and dimension.

## Database Setup

The project uses SQLite by default (`DB_ENGINE=sqlite`):

```powershell
cd rag_project
python manage.py migrate
python manage.py createsuperuser
```

If migration files have not been generated yet in a clean checkout, run `python manage.py makemigrations rag_app` before `python manage.py migrate`.

To use PostgreSQL instead, set `DB_ENGINE=postgresql` along with `DB_NAME`, `DB_USER`, and `DB_PASSWORD` in `.env` (and run `CREATE EXTENSION IF NOT EXISTS vector;` in your database if you plan to migrate vector storage to `pgvector`). Missing required PostgreSQL credentials intentionally raise `ImproperlyConfigured`.

## Run

```powershell
cd rag_project
python manage.py runserver
```

Open:

- Chat & Upload Workspace: http://127.0.0.1:8000/
- Django Admin: http://127.0.0.1:8000/admin/

## Usage

1. Open `/` and use the upload panel to select a text-based PDF or DOCX file.
2. Add a title, source type, optional source URL, and sensitivity label.
3. Submit the document. The application extracts text and creates paragraph-aware chunks of up to 250 characters with a 40-character overlap, then generates an embedding for every chunk.
4. Ask a question in English or Hong Kong Traditional Chinese in the chat panel.
5. The system asks the configured chat model to expand the question into formal or synonymous search phrases, embeds the original question plus up to three expanded queries, and compares each stored chunk against all query vectors using the smallest cosine distance.
6. The system selects up to four matching chunks within a maximum cosine distance of `0.55`, sends them to the chat model as context, and logs expanded queries and retrieved chunk details in the server console.
7. Streamed Markdown replies are rendered in the browser with `marked.js`, along with the selected route and source citation metadata.
8. If a matched document is marked sensitive, chat generation is forced onto the local Ollama route.

Text must be extractable from the PDF. Scanned or image-only PDFs require OCR before ingestion.

## Routing Behavior

| Setting or document state | Result |
|---|---|
| `LLM_MODE=cloud` | Use the configured cloud chat model for eligible non-sensitive queries. |
| `LLM_MODE=local` | Use the configured local chat model for chat queries. |
| Matched document has `is_sensitive=true` | Force the chat response through the local chat model. |
| No chunk meets the retrieval threshold | Decline to speculate and ask for a more relevant document or question. |

`EMBEDDING_MODE` operates independently from chat routing. In `settings.py`, `LOCAL_ONLY_SOURCE_TYPES` and `DEFAULT_SENSITIVE_SOURCE_TYPES` are always subtracted from `CLOUD_ALLOWED_SOURCE_TYPES` so misconfiguration cannot whitelist sensitive categories for cloud routing; leaving `CLOUD_ALLOWED_SOURCE_TYPES` blank disables cloud routing for source-type policy checks. In `rag_service.py`, document-level sensitivity (`is_sensitive`) and policy sets should be reviewed together when adapting this demo for strict production environments.

## Query Expansion and Retrieval Tuning

When query expansion is enabled:

- The configured LLM generates 2–3 formal or synonymous search phrases for the user's question.
- The original question is always retained as the first search query.
- Duplicate and empty expansion values are removed.
- The search set is capped at four queries.
- If JSON parsing or the LLM call fails, retrieval falls back to the original question.
- Each chunk is scored against every query vector, keeping the smallest cosine distance.

Default retrieval settings:

| Setting | Default |
|---|---|
| Chunk size | 250 characters |
| Chunk overlap | 40 characters |
| Maximum returned chunks | 4 |
| Maximum cosine distance | `0.55` |

Set `use_query_expansion=False` in `retrieve_context()` to disable expansion and retrieve using only the original question.

## JSON APIs

All document and chat JSON endpoints are available under `/api/`.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/documents/` | List documents |
| `POST` | `/api/documents/` | Upload a PDF/DOCX document |
| `GET` | `/api/documents/<id>/` | Get document details |
| `DELETE` | `/api/documents/<id>/` | Delete a document |
| `GET` | `/api/sessions/<session_key>/` | Read session history |
| `POST` | `/api/chat/` | Send a non-streaming chat request |
| `POST` | `/api/chat/stream/` | Send a Server-Sent Events streaming request |

### Upload example

```powershell
curl.exe -X POST "[http://127.0.0.1:8000/api/documents/](http://127.0.0.1:8000/api/documents/)" `
  -F "file=@.\sample.pdf" `
  -F "title=Sample Transport Guide" `
  -F "source_type=public" `
  -F "is_sensitive=false"
```

### Non-streaming chat example

```powershell
curl.exe -X POST "[http://127.0.0.1:8000/api/chat/](http://127.0.0.1:8000/api/chat/)" `
  -H "Content-Type: application/json" `
  -d '{\"message\":\"點去香港國際機場？\",\"session_key\":\"demo-session\"}'
```

The SSE endpoint accepts the same JSON body and emits `meta`, `delta`, `done`, or `error` events.

## Configuration Reference

| Variable | Default (`settings.py`) | Purpose |
|---|---|---|
| `DJANGO_DEBUG` | `False` | Django debug mode (`.env.example` sets `True` for local dev) |
| `DJANGO_SECRET_KEY` | Required when `DEBUG=False` | Django secret key (dev fallback only when `DEBUG=True`) |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma-separated allowed hostnames |
| `DB_ENGINE` | `sqlite` | Database backend: `sqlite` or `postgresql` |
| `DB_NAME` / `DB_USER` / `DB_PASSWORD` | Empty (required for PostgreSQL) | PostgreSQL credentials when `DB_ENGINE=postgresql` |
| `DB_HOST` / `DB_PORT` | `127.0.0.1` / `5432` | PostgreSQL host and port |
| `LLM_MODE` | `cloud` | Chat route: `cloud` or `local` |
| `EMBEDDING_MODE` | `local` | Embedding route: `cloud` or `local` |
| `EMBEDDING_DIM` | `768` | Configured embedding dimension |
| `LOCAL_BASE_URL` | `http://127.0.0.1:11434/v1` | Ollama OpenAI-compatible endpoint |
| `LOCAL_API_KEY` | `ollama` | Ollama-compatible API key |
| `LOCAL_CHAT_MODEL` | `qwen2.5:7b` | Local chat model |
| `LOCAL_EMBED_MODEL` | `nomic-embed-text` | Local embedding model |
| `CLOUD_API_KEY` | Empty | OpenRouter API key (keep only in untracked `.env`) |
| `CLOUD_BASE_URL` | `https://openrouter.ai/api/v1` | OpenRouter endpoint |
| `CLOUD_CHAT_MODEL` | `deepseek/deepseek-v4.1-flash` | Cloud chat model |
| `CLOUD_EMBED_MODEL` | `text-embedding-3-small` | Cloud embedding model |
| `SOURCE_TYPE_CHOICES` | `public`, `faq`, `internal`, `restricted`, `confidential` | Comma-separated `value:label` source categories |
| `DEFAULT_SOURCE_TYPE` | `public` | Default source category |
| `DEFAULT_SENSITIVE_SOURCE_TYPES` | `internal,restricted,confidential` | Categories treated as sensitive by default |
| `LOCAL_ONLY_SOURCE_TYPES` | `internal,restricted,confidential` | Categories restricted to local routing (override cloud allowlist) |
| `CLOUD_ALLOWED_SOURCE_TYPES` | `public,faq` | Categories permitted for cloud routing (blank blocks cloud) |
| `STRICT_SOURCE_TYPE_VALIDATION` | `true` | Reject or fall back unrecognized `source_type` values |
| `CORS_ALLOWED_ORIGINS` | Empty | Comma-separated explicit origins for separate frontends |
| `CORS_ALLOW_CREDENTIALS` | `False` | Allow credentialed CORS requests (never pair with allow-all) |
| `CSRF_TRUSTED_ORIGINS` | Empty | Comma-separated trusted origins for HTTPS/cross-origin POSTs |
| `ENABLE_HTTPS_SECURITY` | `False` | Enable SSL redirect, secure cookies, and HSTS in HTTPS deployments |

## Development Checks

Run Django system checks and tests:

```powershell
cd rag_project
python manage.py check
python manage.py test
```

## Security and Deployment Notes

- Keep `.env` out of source control and never commit real API keys or sample files containing personal data.
- Production defaults fail closed: `DJANGO_DEBUG` defaults to `False`, `DJANGO_SECRET_KEY` is required when `DEBUG=False`, and `DJANGO_ALLOWED_HOSTS` defaults to `127.0.0.1,localhost`.
- Cross-origin access uses explicit allowlists only (`CORS_ALLOWED_ORIGINS` is empty and `CORS_ALLOW_CREDENTIALS` is `False` by default). Never combine `CORS_ALLOW_CREDENTIALS=True` with `CORS_ALLOW_ALL_ORIGINS=True`.
- `LOCAL_ONLY_SOURCE_TYPES` and `DEFAULT_SENSITIVE_SOURCE_TYPES` are automatically stripped from `CLOUD_ALLOWED_SOURCE_TYPES` in `settings.py` to prevent accidental policy overlap.
- When enabling `ENABLE_HTTPS_SECURITY=True` behind a reverse proxy such as Nginx or Cloudflare Tunnel, configure `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")` in `settings.py` to avoid redirect loops.
- Uploaded files and chat history remain local in `db.sqlite3` and `rag_project/media/` by default. Review data classification, authentication, and RBAC requirements before exposing this demo beyond localhost.
