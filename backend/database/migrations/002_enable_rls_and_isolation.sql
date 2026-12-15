-- ============================================================================
-- Migration 002: Enable Strict Row-Level Security (RLS) & Zero-Anon Isolation
-- ============================================================================
-- PageWise uses custom backend OTP + scrypt + signed HttpOnly cookie auth
-- rather than Supabase Auth JWTs. Accordingly:
--   1. Direct anon/authenticated browser requests using the public SUPABASE_KEY
--      are denied ALL read/write access at both table privilege and RLS layers.
--   2. Only the FastAPI backend (using SUPABASE_SERVICE_ROLE_KEY exclusively on
--      the server) accesses PostgreSQL AFTER validating the PageWise user
--      session and record ownership in backend/dependencies.py & routes/.
-- ============================================================================

-- Enable and force RLS across every table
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

-- Revoke all direct table and sequence access from anon and authenticated roles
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

-- Restrict schema/table/sequence access strictly to backend service_role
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

-- Note: No permissive policies are created for anon/authenticated.
-- With RLS enabled and privileges revoked, any request using only a public
-- anon/publishable key is blocked from viewing or modifying student records.
