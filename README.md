# PageWise 📚
### AI-Powered PDF Learning Assistant

PageWise is a PDF-based AI learning assistant built using **Retrieval-Augmented Generation (RAG)**. It allows users to upload PDFs, ask questions, and receive answers grounded in the uploaded documents.

The main focus of this project is implementing the complete RAG pipeline — from PDF processing and embedding generation to semantic retrieval and answer generation.

---

## 🔍 RAG Architecture

PageWise follows two major stages: **Document Indexing** and **Retrieval & Generation**.

```mermaid
flowchart TD
    A["📄 PDF Upload"] --> B["Text Extraction"]
    B --> C["Text Chunking"]
    C --> D["Embedding Generation"]
    D --> E[("ChromaDB")]

    F["💬 User Query"] --> G["Query Embedding"]
    G --> H["Similarity Search"]
    E --> H
    H --> I["Relevant Chunks"]
    I --> J["Prompt Construction"]
    J --> K["Groq LLM"]
    K --> L["Grounded Answer + Page References"]

    style E fill:#e9ddff,stroke:#805ad5,color:#30204a
    style K fill:#e9ddff,stroke:#805ad5,color:#30204a
    style L fill:#dcfce7,stroke:#16a34a,color:#14532d
```

## ⚙️ How the RAG Pipeline Works

### 1. Document Processing

PDF text is extracted page by page using **PyMuPDF** and prepared for further processing.

```mermaid
flowchart LR
    A["PDF"] --> B["PyMuPDF"]
    B --> C["Text Extraction"]
    C --> D["Preprocessing"]
    D --> E["Clean Text"]
```

### 2. Chunking & Embeddings

The extracted text is divided into smaller, overlapping chunks. Each chunk is converted into a dense vector using Sentence Transformers.

```mermaid
flowchart TD
    A["Extracted Text"] --> B["Text Splitter"]
    B --> C["Chunk 1"]
    B --> D["Chunk 2"]
    B --> E["Chunk 3"]
    C --> F["all-MiniLM-L6-v2"]
    D --> F
    E --> F
    F --> G["Dense Vector Embeddings"]
```

| Configuration | Value |
|---|---|
| Chunk Size | 1000 |
| Chunk Overlap | 200 |
| Embedding Model | all-MiniLM-L6-v2 |

### 3. Vector Storage & Retrieval

Embeddings and their associated document information are stored in **ChromaDB**. When a question is asked, its embedding is compared with stored vectors to retrieve relevant chunks.

```mermaid
flowchart TD
    A["User Question"] --> B["Query Embedding"]
    B --> C["ChromaDB Search"]
    D[("Stored Vectors")] --> C
    C --> E["Similarity Matching"]
    E --> F["Top-K Relevant Chunks"]
    F --> G["Retrieved Context"]
```

### 4. Answer Generation

The retrieved context and user question are passed to the Groq language model through a RAG prompt.

```mermaid
flowchart LR
    A["User Question"] --> C["RAG Prompt"]
    B["Retrieved Context"] --> C
    C --> D["Groq LLM"]
    D --> E["Document-Grounded Answer"]
```

The prompt instructs the model to answer using the provided document context and indicate when sufficient information is unavailable.

### 5. Document Summarization

PageWise also supports document summarization using a batch-based Map-Reduce approach.

```mermaid
flowchart TD
    A["Document Chunks"] --> B["Map: Batch Summaries"]
    B --> C["Reduce: Combine Summaries"]
    C --> D["Final Summary"]
```

---

## 🛠️ Tech Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| PDF Processing | PyMuPDF |
| Text Splitting | LangChain |
| Embeddings | Sentence Transformers |
| Embedding Model | all-MiniLM-L6-v2 |
| Vector Database | ChromaDB |
| LLM | Groq |
| Database & Authentication | Supabase |

---

## 🚀 Run Locally

**1. Clone the repository**

```bash
git clone https://github.com/vedikadubey16-crypto/PageWise.git
cd PageWise
```

**2. Create and activate virtual environment**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**3. Install dependencies**

```bash
pip install -e .
```

**4. Configure environment variables**

Create a `.env` file using `.env.example` and add the required API credentials.

**5. Start the backend**

```bash
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001 --reload
```

API documentation: `http://127.0.0.1:8001/docs`

---

## 🎯 Project Focus

PageWise explores the practical implementation of RAG by connecting document processing, semantic embeddings, vector search, and LLM-based generation into one workflow.

**From PDF to embeddings, from retrieval to grounded answers — the core of PageWise is RAG.**

[View Repository on GitHub](https://github.com/vedikadubey16-crypto/PageWise)
