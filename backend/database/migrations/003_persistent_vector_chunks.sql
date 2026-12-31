-- ============================================================================
-- Migration 003: Persistent Vector Chunk Backing Store for Serverless ChromaDB
-- ============================================================================
-- Preserves exact all-MiniLM-L6-v2 384-d embeddings, metadata, and user/session
-- isolation across ephemeral Vercel /tmp cold starts so ChromaDB collections
-- rehydrate transparently without losing indexed documents or citations.
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.document_chunks (
    chunk_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    document_id TEXT NOT NULL REFERENCES public.documents(document_id) ON DELETE CASCADE,
    user_id TEXT NULL REFERENCES public.user_profiles(user_id) ON DELETE CASCADE,
    document_name TEXT NOT NULL,
    page_number INTEGER NOT NULL CHECK (page_number >= 1),
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    text TEXT NOT NULL,
    embedding JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_document_chunks_session_doc
    ON public.document_chunks (session_id, document_id, page_number ASC, chunk_index ASC);

CREATE INDEX IF NOT EXISTS idx_document_chunks_user_id
    ON public.document_chunks (user_id);

ALTER TABLE public.document_chunks ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.document_chunks FROM anon, authenticated;
GRANT ALL PRIVILEGES ON TABLE public.document_chunks TO service_role;
