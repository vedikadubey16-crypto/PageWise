-- ============================================================================
-- PageWise Consolidated Supabase Schema & RLS Migration
-- Equivalent to running:
--   1. backend/database/migrations/001_initial_schema.sql
--   2. backend/database/migrations/002_enable_rls_and_isolation.sql
-- ============================================================================

-- ---- 001: Tables, Foreign Keys, Indexes & Triggers -------------------------

CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

CREATE TABLE IF NOT EXISTS public.user_profiles (
    user_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_login_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_user_profiles_email
    ON public.user_profiles (email);

DROP TRIGGER IF EXISTS trg_user_profiles_updated_at ON public.user_profiles;
CREATE TRIGGER trg_user_profiles_updated_at
    BEFORE UPDATE ON public.user_profiles
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

CREATE TABLE IF NOT EXISTS public.otp_verifications (
    id BIGSERIAL PRIMARY KEY,
    email TEXT NOT NULL,
    purpose TEXT NOT NULL CHECK (purpose IN ('register', 'reset')),
    otp_hash TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    resend_timestamps JSONB NOT NULL DEFAULT '[]'::jsonb,
    last_sent_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (email, purpose)
);

CREATE INDEX IF NOT EXISTS idx_otp_verifications_lookup
    ON public.otp_verifications (email, purpose);

CREATE TABLE IF NOT EXISTS public.documents (
    document_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    user_id TEXT NULL REFERENCES public.user_profiles(user_id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    file_size_bytes BIGINT NOT NULL,
    page_count INTEGER NOT NULL DEFAULT 0,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'extracting', 'chunking', 'embedding', 'indexed', 'failed')),
    status_message TEXT NOT NULL DEFAULT 'Queued for processing',
    error_detail TEXT NULL,
    pdf_title TEXT NULL,
    pdf_author TEXT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processed_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_documents_session_uploaded
    ON public.documents (session_id, uploaded_at DESC);

CREATE INDEX IF NOT EXISTS idx_documents_user_id
    ON public.documents (user_id);

DROP TRIGGER IF EXISTS trg_documents_updated_at ON public.documents;
CREATE TRIGGER trg_documents_updated_at
    BEFORE UPDATE ON public.documents
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

CREATE TABLE IF NOT EXISTS public.chat_messages (
    id BIGSERIAL PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES public.documents(document_id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    user_id TEXT NULL REFERENCES public.user_profiles(user_id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    sources JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_session_doc
    ON public.chat_messages (session_id, document_id, created_at ASC, id ASC);

CREATE TABLE IF NOT EXISTS public.document_summaries (
    id BIGSERIAL PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES public.documents(document_id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    user_id TEXT NULL REFERENCES public.user_profiles(user_id) ON DELETE CASCADE,
    summary_type TEXT NOT NULL
        CHECK (summary_type IN ('complete', 'section', 'short', 'detailed', 'important_points', 'concepts')),
    content TEXT NOT NULL DEFAULT '',
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    chunks_processed INTEGER NOT NULL DEFAULT 0,
    batches_processed INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (session_id, document_id, summary_type)
);

CREATE INDEX IF NOT EXISTS idx_document_summaries_lookup
    ON public.document_summaries (session_id, document_id, summary_type);

DROP TRIGGER IF EXISTS trg_document_summaries_updated_at ON public.document_summaries;
CREATE TRIGGER trg_document_summaries_updated_at
    BEFORE UPDATE ON public.document_summaries
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

CREATE TABLE IF NOT EXISTS public.quizzes (
    quiz_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES public.user_profiles(user_id) ON DELETE CASCADE,
    document_id TEXT NOT NULL REFERENCES public.documents(document_id) ON DELETE CASCADE,
    document_name TEXT NOT NULL,
    title TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('quick', 'topic_wise', 'practice')),
    difficulty TEXT NOT NULL CHECK (difficulty IN ('easy', 'medium', 'hard')),
    question_format TEXT NOT NULL CHECK (question_format IN ('mcq', 'true_false', 'mixed')),
    selected_topic TEXT NULL,
    total_questions INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'submitted')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    submitted_at TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS idx_quizzes_user_created
    ON public.quizzes (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_quizzes_document_id
    ON public.quizzes (document_id);

CREATE TABLE IF NOT EXISTS public.quiz_questions (
    id BIGSERIAL PRIMARY KEY,
    quiz_id TEXT NOT NULL REFERENCES public.quizzes(quiz_id) ON DELETE CASCADE,
    question_id TEXT NOT NULL,
    question_order INTEGER NOT NULL DEFAULT 0,
    question_text TEXT NOT NULL,
    question_type TEXT NOT NULL CHECK (question_type IN ('mcq', 'true_false')),
    options JSONB NOT NULL,
    correct_answer TEXT NOT NULL,
    explanation TEXT NOT NULL,
    topic TEXT NOT NULL,
    page_number INTEGER NULL,
    UNIQUE (quiz_id, question_id)
);

CREATE INDEX IF NOT EXISTS idx_quiz_questions_order
    ON public.quiz_questions (quiz_id, question_order ASC);

CREATE TABLE IF NOT EXISTS public.quiz_attempts (
    attempt_id BIGSERIAL PRIMARY KEY,
    quiz_id TEXT NOT NULL UNIQUE REFERENCES public.quizzes(quiz_id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES public.user_profiles(user_id) ON DELETE CASCADE,
    document_id TEXT NOT NULL REFERENCES public.documents(document_id) ON DELETE CASCADE,
    user_responses JSONB NOT NULL DEFAULT '{}'::jsonb,
    score INTEGER NOT NULL,
    correct_count INTEGER NOT NULL,
    incorrect_count INTEGER NOT NULL,
    total_questions INTEGER NOT NULL,
    percentage NUMERIC(5, 2) NOT NULL,
    topic_performance JSONB NOT NULL DEFAULT '[]'::jsonb,
    weak_topics JSONB NOT NULL DEFAULT '[]'::jsonb,
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_quiz_attempts_user_submitted
    ON public.quiz_attempts (user_id, submitted_at DESC);

CREATE TABLE IF NOT EXISTS public.learning_analytics (
    id BIGSERIAL PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES public.user_profiles(user_id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    questions_attempted INTEGER NOT NULL DEFAULT 0,
    correct_answers INTEGER NOT NULL DEFAULT 0,
    incorrect_answers INTEGER NOT NULL DEFAULT 0,
    accuracy_percentage NUMERIC(5, 2) NOT NULL DEFAULT 0.00,
    is_weak_topic BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, topic)
);

CREATE INDEX IF NOT EXISTS idx_learning_analytics_user
    ON public.learning_analytics (user_id, accuracy_percentage ASC);

DROP TRIGGER IF EXISTS trg_learning_analytics_updated_at ON public.learning_analytics;
CREATE TRIGGER trg_learning_analytics_updated_at
    BEFORE UPDATE ON public.learning_analytics
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

CREATE TABLE IF NOT EXISTS public.user_activities (
    activity_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES public.user_profiles(user_id) ON DELETE CASCADE,
    document_id TEXT NOT NULL,
    document_name TEXT NOT NULL,
    activity_type TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_user_activities_user_created
    ON public.user_activities (user_id, created_at DESC);

-- ---- 002: Strict Row-Level Security & Zero-Anon Isolation ----------------

ALTER TABLE public.user_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.otp_verifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_summaries ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.quizzes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.quiz_questions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.quiz_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.learning_analytics ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_activities ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE
    public.user_profiles,
    public.otp_verifications,
    public.documents,
    public.chat_messages,
    public.document_summaries,
    public.quizzes,
    public.quiz_questions,
    public.quiz_attempts,
    public.learning_analytics,
    public.user_activities
FROM anon, authenticated;

REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated;

GRANT USAGE ON SCHEMA public TO service_role;
GRANT ALL PRIVILEGES ON TABLE
    public.user_profiles,
    public.otp_verifications,
    public.documents,
    public.chat_messages,
    public.document_summaries,
    public.quizzes,
    public.quiz_questions,
    public.quiz_attempts,
    public.learning_analytics,
    public.user_activities
TO service_role;

GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT ALL ON TABLES TO service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT ALL ON SEQUENCES TO service_role;
