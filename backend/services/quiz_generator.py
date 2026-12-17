"""PDF-grounded quiz generation using existing VectorStore chunks and Groq LLM config."""

from contextlib import contextmanager
import re
import threading
from typing import Any, Optional
from uuid import uuid4

from backend.models.quiz_schemas import (
    QuestionFormat,
    QuestionType,
    QuizDifficulty,
    QuizMode,
    QuizQuestionFull,
    QuizRecord,
)
from backend.models.schemas import DocumentMetadata
from backend.services.llm_client import (
    LLMConfigurationError,
    LLMInvocationError,
    get_chat_llm,
    invoke_llm,
)
from backend.services.vector_store import StoredChunk, VectorStore, get_vector_store
from backend.utils.text_utils import parse_json_object


class QuizGenerationError(RuntimeError):
    """Base error for quiz generation failures."""


class QuizNoTextError(QuizGenerationError):
    """Raised when no extracted text chunks exist for the PDF."""


class InsufficientContentError(QuizGenerationError):
    """Raised when the PDF lacks enough content for the requested quiz."""


class QuizRateLimitError(QuizGenerationError):
    """Raised when Groq API returns a 429 rate-limit or TPM/daily quota error."""


class QuizInProgressError(QuizGenerationError):
    """Raised when duplicate concurrent quiz generation is requested for the same document."""


_ACTIVE_QUIZ_LOCK = threading.Lock()
_ACTIVE_QUIZ_JOBS: set[tuple[str, str, str, str]] = set()


@contextmanager
def _claim_quiz_job(user_id: str, document_id: str, mode: str, topic: str):
    key = (user_id, document_id, mode, topic.lower())
    with _ACTIVE_QUIZ_LOCK:
        if key in _ACTIVE_QUIZ_JOBS:
            raise QuizInProgressError(
                "Quiz generation is already in progress for this document. Please wait for it to finish."
            )
        _ACTIVE_QUIZ_JOBS.add(key)
    try:
        yield
    finally:
        with _ACTIVE_QUIZ_LOCK:
            _ACTIVE_QUIZ_JOBS.discard(key)


_TOPICS_SYSTEM_PROMPT = """You are PageWise, an educational assessment assistant.
Inspect ONLY the provided PDF excerpts and identify the main topics actually covered in the document.
Return ONLY valid JSON:
{"topics": ["Topic 1", "Topic 2"]}
List 3 to 8 concise, distinct topics directly grounded in the excerpts. Do not invent topics."""

_QUIZ_SYSTEM_PROMPT = """You are PageWise, an educational assessment generator.
Generate quiz questions strictly from the provided PDF excerpts ONLY.

Rules:
1. Base every question, option, correct answer, and explanation strictly on facts explicitly present in the provided PDF excerpts. Do NOT use external knowledge.
2. If the provided excerpts do not contain enough distinct factual material to generate the requested number of accurate questions, return ONLY:
   {"insufficient_content": true, "reason": "Brief explanation of what is missing."}
3. For MCQ questions: provide exactly 4 plausible, distinct options and ensure `correct_answer` matches one of those 4 options verbatim.
4. For True/False questions: provide options ["True", "False"] and `correct_answer` as "True" or "False".
5. Tag each question with a concise `topic` from the document, the source `page_number` (integer), and a short PDF-grounded `explanation`.
6. Return ONLY valid JSON matching this schema:
{
  "insufficient_content": false,
  "questions": [
    {
      "question_text": "...",
      "question_type": "mcq",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "correct_answer": "Option A",
      "explanation": "Grounded explanation citing the document.",
      "topic": "Topic Name",
      "page_number": 1
    }
  ]
}"""


def _sample_even_chunks(chunks: list[StoredChunk], max_chunks: int) -> list[StoredChunk]:
    """Select chunks distributed evenly from start to end of the PDF."""
    if len(chunks) <= max_chunks:
        return list(chunks)
    if max_chunks <= 1:
        return [chunks[0]]
    step = (len(chunks) - 1) / (max_chunks - 1)
    indices = sorted({round(i * step) for i in range(max_chunks)})
    return [chunks[idx] for idx in indices]


def _select_topic_chunks(
    chunks: list[StoredChunk], topic: str, max_chunks: int = 12
) -> list[StoredChunk]:
    """Filter and rank document chunks relevant to the selected topic."""
    phrase = " ".join(topic.lower().split())
    tokens = [t for t in re.findall(r"[a-z0-9]{3,}", phrase)]
    scored: list[tuple[int, StoredChunk]] = []

    for chunk in chunks:
        lower_text = chunk.text.lower()
        score = 0
        if phrase and phrase in lower_text:
            score += 10
        for tok in tokens:
            if tok in lower_text:
                score += 2
        if score > 0:
            scored.append((score, chunk))

    scored.sort(key=lambda item: (-item[0], item[1].page_number, item[1].chunk_index))
    return [item[1] for item in scored[:max_chunks]]


def _format_excerpts(chunks: list[StoredChunk], max_chars: int = 14000) -> str:
    parts: list[str] = []
    total = 0
    for chunk in chunks:
        block = f"[Page {chunk.page_number} | Chunk {chunk.chunk_index}]\n{chunk.text}"
        if parts and total + len(block) > max_chars:
            break
        parts.append(block)
        total += len(block)
    return "\n\n---\n\n".join(parts)


def _invoke_with_rate_limit_check(llm: Any, messages: list[Any]) -> str:
    try:
        return invoke_llm(llm, messages)
    except LLMConfigurationError:
        raise
    except LLMInvocationError as exc:
        msg = str(exc).lower()
        if "429" in msg or "rate limit" in msg or "rate_limit" in msg or "resource_exhausted" in msg or "quota" in msg or "tpm" in msg:
            raise QuizRateLimitError(
                "Groq rate limit or quota reached (429). Please wait a moment and try again."
            ) from exc
        raise QuizGenerationError(str(exc)) from exc


def _normalize_question(raw: dict[str, Any], fallback_topic: str) -> Optional[QuizQuestionFull]:
    q_text = str(raw.get("question_text") or "").strip()
    if not q_text:
        return None

    raw_type = str(raw.get("question_type") or "mcq").strip().lower()
    is_tf = raw_type in {"true_false", "true/false", "tf", "boolean"}

    if is_tf:
        q_type = QuestionType.TRUE_FALSE
        options = ["True", "False"]
        raw_ans = str(raw.get("correct_answer") or "").strip().lower()
        if raw_ans in {"true", "t", "yes"}:
            correct_answer = "True"
        elif raw_ans in {"false", "f", "no"}:
            correct_answer = "False"
        else:
            return None
    else:
        q_type = QuestionType.MCQ
        raw_opts = raw.get("options")
        if not isinstance(raw_opts, list):
            return None
        dedup_opts: list[str] = []
        seen_opts: set[str] = set()
        for opt in raw_opts:
            cleaned = str(opt).strip()
            if cleaned and cleaned.lower() not in seen_opts:
                seen_opts.add(cleaned.lower())
                dedup_opts.append(cleaned)
        if len(dedup_opts) != 4:
            return None
        options = dedup_opts

        raw_ans = str(raw.get("correct_answer") or "").strip()
        match = next((o for o in options if o.lower() == raw_ans.lower()), None)
        if match is None:
            return None
        correct_answer = match

    explanation = str(raw.get("explanation") or "").strip()
    if not explanation:
        return None

    topic = str(raw.get("topic") or fallback_topic or "General").strip()
    page_number: Optional[int] = None
    if raw.get("page_number") is not None:
        try:
            page_number = int(raw["page_number"])
        except (TypeError, ValueError):
            page_number = None

    return QuizQuestionFull(
        question_id=f"q_{uuid4().hex[:10]}",
        question_text=q_text,
        question_type=q_type,
        options=options,
        correct_answer=correct_answer,
        explanation=explanation,
        topic=topic,
        page_number=page_number,
    )


class QuizGeneratorService:
    """Generates PDF-grounded quizzes using stored document chunks and configured Groq LLM."""

    def __init__(
        self,
        vector_store: Optional[VectorStore] = None,
        llm: Optional[Any] = None,
    ) -> None:
        self._vector_store = vector_store
        self._llm = llm

    def _get_vector_store(self) -> VectorStore:
        return self._vector_store or get_vector_store()

    def _get_llm(self) -> Any:
        return self._llm or get_chat_llm()

    def extract_document_topics(self, document: DocumentMetadata) -> list[str]:
        """Extract concise topic labels present in the uploaded PDF."""
        chunks = self._get_vector_store().get_document_chunks(
            document.session_id, document.document_id
        )
        if not chunks:
            raise QuizNoTextError("No extracted text is available for this PDF.")

        sampled = _sample_even_chunks(chunks, max_chunks=10)
        excerpts = _format_excerpts(sampled, max_chars=9000)
        if len(excerpts.strip()) < 60:
            raise InsufficientContentError(
                "This PDF does not contain enough extractable text to identify topics."
            )

        from langchain_core.messages import HumanMessage, SystemMessage

        llm = self._get_llm()
        raw = _invoke_with_rate_limit_check(
            llm,
            [
                SystemMessage(content=_TOPICS_SYSTEM_PROMPT),
                HumanMessage(
                    content=f"Document: {document.filename}\n\nExcerpts:\n{excerpts}"
                ),
            ],
        )
        parsed = parse_json_object(raw)
        if not parsed or not isinstance(parsed.get("topics"), list):
            raise QuizGenerationError("Failed to parse topics from the uploaded document.")

        seen: set[str] = set()
        topics: list[str] = []
        for item in parsed["topics"]:
            clean = str(item).strip()
            if clean and clean.lower() not in seen:
                seen.add(clean.lower())
                topics.append(clean)
        if not topics:
            raise InsufficientContentError("No clear topics were identified in this PDF.")
        return topics[:10]

    def _resolve_target_count(
        self, mode: QuizMode, requested_count: Optional[int]
    ) -> int:
        if mode == QuizMode.QUICK:
            return 5
        if mode == QuizMode.TOPIC_WISE:
            return requested_count if requested_count in {5, 6, 7, 8, 9, 10} else 5
        # Practice Test: 10 or 20 questions
        if requested_count == 20:
            return 20
        return 10

    def generate_quiz(
        self,
        user_id: str,
        document: DocumentMetadata,
        mode: QuizMode,
        difficulty: QuizDifficulty,
        question_format: QuestionFormat,
        selected_topic: Optional[str] = None,
        question_count: Optional[int] = None,
    ) -> QuizRecord:
        """Generate a validated, PDF-grounded quiz and return a QuizRecord."""
        clean_topic = (selected_topic or "").strip() or None
        if mode == QuizMode.TOPIC_WISE and not clean_topic:
            raise QuizGenerationError(
                "Please select or enter a topic from the PDF for Topic-Wise Quiz."
            )

        with _claim_quiz_job(user_id, document.document_id, mode.value, clean_topic or ""):
            return self._generate_quiz_locked(
                user_id=user_id,
                document=document,
                mode=mode,
                difficulty=difficulty,
                question_format=question_format,
                selected_topic=clean_topic,
                question_count=question_count,
            )

    def _generate_quiz_locked(
        self,
        user_id: str,
        document: DocumentMetadata,
        mode: QuizMode,
        difficulty: QuizDifficulty,
        question_format: QuestionFormat,
        selected_topic: Optional[str],
        question_count: Optional[int],
    ) -> QuizRecord:
        chunks = self._get_vector_store().get_document_chunks(
            document.session_id, document.document_id
        )
        if not chunks:
            raise QuizNoTextError("No extracted text is available for this PDF.")

        target_count = self._resolve_target_count(mode, question_count)
        clean_topic = selected_topic

        if mode == QuizMode.TOPIC_WISE:
            if not clean_topic:
                raise QuizGenerationError(
                    "Please select or enter a topic from the PDF for Topic-Wise Quiz."
                )
            selected_chunks = _select_topic_chunks(chunks, clean_topic, max_chunks=12)
            if not selected_chunks:
                raise InsufficientContentError(
                    f"The uploaded PDF does not contain sufficient content about '{clean_topic}'."
                )
        elif mode == QuizMode.PRACTICE:
            selected_chunks = _sample_even_chunks(chunks, max_chunks=18)
        else:
            selected_chunks = _sample_even_chunks(chunks, max_chunks=12)

        total_chars = sum(len(c.text.strip()) for c in selected_chunks)
        min_required_chars = max(120, target_count * 35)
        if total_chars < min_required_chars:
            raise InsufficientContentError(
                f"The uploaded PDF does not contain sufficient text ({total_chars} characters) "
                f"to generate {target_count} distinct grounded questions."
            )

        from langchain_core.messages import HumanMessage, SystemMessage

        llm = self._get_llm()

        # Generate in batches of up to 10 questions so Practice Test (20 Qs) stays well within output limits.
        batch_targets = [10, 10] if target_count == 20 else [target_count]
        chunk_groups = (
            [selected_chunks[: len(selected_chunks) // 2] or selected_chunks, selected_chunks[len(selected_chunks) // 2 :] or selected_chunks]
            if len(batch_targets) == 2
            else [selected_chunks]
        )

        collected_questions: list[QuizQuestionFull] = []
        seen_stems: set[str] = set()

        format_instruction = {
            QuestionFormat.MCQ: "Generate ONLY multiple-choice questions (question_type='mcq') with 4 options each.",
            QuestionFormat.TRUE_FALSE: "Generate ONLY True/False questions (question_type='true_false') with options ['True', 'False'].",
            QuestionFormat.MIXED: "Generate a balanced mix of multiple-choice ('mcq') and True/False ('true_false') questions.",
        }[question_format]

        difficulty_instruction = {
            QuizDifficulty.EASY: "Difficulty: Easy — focus on foundational definitions, explicit facts, and core concepts.",
            QuizDifficulty.MEDIUM: "Difficulty: Medium — test conceptual understanding, comparisons, and applied comprehension.",
            QuizDifficulty.HARD: "Difficulty: Hard — test deeper synthesis, subtle distinctions, and multi-detail reasoning grounded in the text.",
        }[difficulty]

        topic_instruction = (
            f"Focus strictly on the topic: '{clean_topic}'. Every question must relate to '{clean_topic}'."
            if mode == QuizMode.TOPIC_WISE and clean_topic
            else "Cover multiple distinct topics and sections represented in the provided excerpts."
        )

        for batch_idx, (batch_count, batch_chunks) in enumerate(
            zip(batch_targets, chunk_groups), start=1
        ):
            excerpts = _format_excerpts(batch_chunks, max_chars=12000)
            avoid_text = (
                ""
                if not seen_stems
                else "\nAvoid repeating these existing questions:\n- "
                + "\n- ".join(list(seen_stems)[:10])
            )
            user_prompt = (
                f"Document Name: {document.filename}\n"
                f"Quiz Mode: {mode.value} (Batch {batch_idx}/{len(batch_targets)})\n"
                f"Requested Questions: {batch_count}\n"
                f"{difficulty_instruction}\n"
                f"{format_instruction}\n"
                f"{topic_instruction}\n"
                f"{avoid_text}\n\n"
                f"PDF Excerpts:\n{excerpts}"
            )
            raw = _invoke_with_rate_limit_check(
                llm,
                [
                    SystemMessage(content=_QUIZ_SYSTEM_PROMPT),
                    HumanMessage(content=user_prompt),
                ],
            )
            parsed = parse_json_object(raw)
            if not parsed:
                raise QuizGenerationError(
                    "Unable to generate a valid structured quiz from the model response."
                )
            if parsed.get("insufficient_content") is True:
                reason = str(parsed.get("reason") or "").strip()
                raise InsufficientContentError(
                    reason
                    or f"The uploaded PDF does not contain sufficient information for {target_count} questions."
                )

            raw_questions = parsed.get("questions")
            if not isinstance(raw_questions, list):
                raise QuizGenerationError("Generated quiz output did not include questions.")

            for raw_q in raw_questions:
                if not isinstance(raw_q, dict):
                    continue
                normalized = _normalize_question(
                    raw_q, fallback_topic=clean_topic or "Document Overview"
                )
                if normalized is None:
                    continue
                stem_key = normalized.question_text.lower()
                if stem_key in seen_stems:
                    continue
                seen_stems.add(stem_key)
                collected_questions.append(normalized)
                if len(collected_questions) >= target_count:
                    break

        if len(collected_questions) < target_count:
            raise InsufficientContentError(
                f"Only {len(collected_questions)} valid grounded questions could be generated "
                f"from this PDF (requested {target_count}). Try a smaller quiz size or broader topic."
            )

        mode_labels = {
            QuizMode.QUICK: "Quick Quiz",
            QuizMode.TOPIC_WISE: f"Topic Quiz: {clean_topic}",
            QuizMode.PRACTICE: f"Practice Test ({target_count} Qs)",
        }

        return QuizRecord(
            quiz_id=f"quiz_{uuid4().hex[:12]}",
            user_id=user_id,
            document_id=document.document_id,
            document_name=document.filename,
            title=f"{mode_labels[mode]} — {document.filename}",
            mode=mode,
            difficulty=difficulty,
            question_format=question_format,
            selected_topic=clean_topic,
            questions=collected_questions[:target_count],
            total_questions=target_count,
        )


def get_quiz_generator() -> QuizGeneratorService:
    """Return default QuizGeneratorService instance."""
    return QuizGeneratorService()
