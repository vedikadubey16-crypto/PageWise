# PageWise — AI-Powered PDF Learning and Document Assistant

PageWise is a full-stack Retrieval-Augmented Generation (RAG) web application that transforms uploaded PDF documents into interactive learning workspaces with grounded Q&A, page-level citations, batch map-reduce summarization, and structured key concept extraction.

## Features

- **PDF Upload & Processing Pipeline**:
  - Upload, inspect, replace, and delete PDFs with live status tracking (`pending` → `extracting` → `chunking` → `embedding` → `indexed`).
  - Page-by-page extraction via **PyMuPDF**, text cleaning, chunking with **LangChain** `RecursiveCharacterTextSplitter`, dense embeddings via **Sentence Transformers** (`all-MiniLM-L6-v2`), and persistent storage in **ChromaDB** with `document_name`, `page_number`, `chunk_id`, and `session_id` metadata.
- **Session Isolation**:
  - Every browser session uses a distinct `session_id` (`X-Session-ID`) enforced across disk storage and ChromaDB metadata filters so documents never leak between sessions.
- **RAG-Based Document Summarization**:
  - Controlled batch map-reduce summarization pipeline (`complete`, `section`, `short`, `detailed`, `important_points`) with Markdown export.
- **Chat With Your PDF**:
  - Multi-turn conversational Q&A grounded strictly in retrieved document chunks, with follow-up query contextualization, expandable source page citations, and explicit refusal when the PDF lacks sufficient information.
- **Key Concepts & Important Points**:
  - Batch RAG extraction of important topics, key concepts with definitions, terminology, and main takeaways with page references.

## Project Structure

```text
PageWise/
├── backend/
│   ├── main.py                  # FastAPI entrypoint
│   ├── config.py                # Environment configuration (.env)
│   ├── dependencies.py          # Session validation & document ownership guards
│   ├── models/schemas.py        # Pydantic schemas
│   ├── routes/                  # health, upload, chat, summary
│   ├── services/                # pdf_processor, embedding_manager, vector_store,
│   │                            # retriever, llm_client, rag_pipeline, summarizer, session_store
│   └── utils/text_utils.py      # Text cleaning, batching, JSON parsing
├── frontend/
│   ├── app.py                   # Streamlit entrypoint
│   ├── api_client.py            # FastAPI HTTP client (migration seam for React)
│   ├── styles.py                # Educational SaaS styling
│   └── components/              # sidebar, dashboard, documents, summary, chat, concepts, settings
├── tests/                       # Automated pytest suite
├── .env.example
├── requirements.txt
└── README.md
```

## Setup & Running Locally

### 1. Create Virtual Environment & Install Dependencies

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` and add your Groq API key:

```bash
cp .env.example .env
```

Edit `.env`:

```env
GROQ_API_KEY=your_actual_groq_api_key
GROQ_MODEL=llama-3.3-70b-versatile
```

### 3. Start the Backend (FastAPI)

```bash
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

### 4. Start the Frontend (Streamlit)

In a second terminal (with the same virtual environment activated):

```bash
streamlit run frontend/app.py
```

## Running Tests

```bash
pytest tests/ -v
```
