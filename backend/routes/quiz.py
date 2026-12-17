"""Authenticated Quiz Generation, Evaluation, and Learning Analytics API routes."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.dependencies import get_owned_document, require_authenticated_user
from backend.models.auth_schemas import UserPublic
from backend.models.quiz_schemas import (
    GenerateQuizRequest,
    LearningAnalyticsResponse,
    QuizPublicResponse,
    QuizQuestionPublic,
    QuizRecord,
    QuizResultsResponse,
    QuizSubmitRequest,
    QuizTopicsResponse,
)
from backend.services.auth_store import get_auth_store
from backend.services.learning_analytics import compute_user_learning_analytics
from backend.services.llm_client import LLMConfigurationError
from backend.services.quiz_evaluator import (
    QuizEvaluationError,
    build_results_from_record,
    evaluate_quiz_submission,
)
from backend.services.quiz_generator import (
    InsufficientContentError,
    QuizGenerationError,
    QuizInProgressError,
    QuizNoTextError,
    QuizRateLimitError,
    get_quiz_generator,
)
from backend.services.quiz_store import get_quiz_store

router = APIRouter(prefix="/api/quiz", tags=["quiz"])


def _user_session_id(user: UserPublic) -> str:
    return f"user_{user.user_id}"


def _to_public_view(quiz: QuizRecord) -> QuizPublicResponse:
    """Strip answer keys and explanations before returning quiz questions."""
    return QuizPublicResponse(
        quiz_id=quiz.quiz_id,
        document_id=quiz.document_id,
        document_name=quiz.document_name,
        title=quiz.title,
        mode=quiz.mode,
        difficulty=quiz.difficulty,
        question_format=quiz.question_format,
        selected_topic=quiz.selected_topic,
        total_questions=quiz.total_questions,
        status=quiz.status,
        created_at=quiz.created_at,
        questions=[
            QuizQuestionPublic(
                question_id=q.question_id,
                question_text=q.question_text,
                question_type=q.question_type,
                options=q.options,
                topic=q.topic,
                page_number=q.page_number,
            )
            for q in quiz.questions
        ],
    )


def _get_owned_quiz(user_id: str, quiz_id: str) -> QuizRecord:
    try:
        quiz = get_quiz_store().get_quiz(user_id, quiz_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    if quiz is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quiz not found.",
        )
    return quiz


def _handle_generation_error(exc: Exception) -> None:
    if isinstance(exc, LLMConfigurationError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if isinstance(exc, QuizRateLimitError):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    if isinstance(exc, (QuizNoTextError, InsufficientContentError)):
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
    if isinstance(exc, QuizInProgressError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    if isinstance(exc, QuizGenerationError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get("/topics/{document_id}", response_model=QuizTopicsResponse)
def get_quiz_topics(
    document_id: str,
    user: UserPublic = Depends(require_authenticated_user),
) -> QuizTopicsResponse:
    """Extract PDF-grounded topic choices for Topic-Wise Quiz mode."""
    session_id = _user_session_id(user)
    document = get_owned_document(session_id, document_id, require_indexed=True)
    generator = get_quiz_generator()
    try:
        topics = generator.extract_document_topics(document)
    except (
        LLMConfigurationError,
        QuizInProgressError,
        QuizRateLimitError,
        QuizNoTextError,
        InsufficientContentError,
        QuizGenerationError,
    ) as exc:
        _handle_generation_error(exc)

    return QuizTopicsResponse(
        document_id=document.document_id,
        document_name=document.filename,
        topics=topics,
    )


@router.get("/analytics", response_model=LearningAnalyticsResponse)
def get_learning_analytics(
    document_id: Optional[str] = Query(default=None),
    user: UserPublic = Depends(require_authenticated_user),
) -> LearningAnalyticsResponse:
    """Return cumulative topic-wise performance and weak-topic recommendations."""
    if document_id:
        get_owned_document(_user_session_id(user), document_id)
    quizzes = get_quiz_store().list_quizzes(user.user_id, document_id=document_id)
    return compute_user_learning_analytics(quizzes)


@router.post(
    "/generate",
    response_model=QuizPublicResponse,
    status_code=status.HTTP_201_CREATED,
)
def generate_quiz(
    payload: GenerateQuizRequest,
    user: UserPublic = Depends(require_authenticated_user),
) -> QuizPublicResponse:
    """Generate a PDF-grounded quiz for the authenticated user's uploaded document."""
    session_id = _user_session_id(user)
    document = get_owned_document(session_id, payload.document_id, require_indexed=True)
    if payload.mode.value == "topic_wise" and not (payload.selected_topic or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please select or enter a topic from the PDF for Topic-Wise Quiz.",
        )
    generator = get_quiz_generator()

    try:
        quiz = generator.generate_quiz(
            user_id=user.user_id,
            document=document,
            mode=payload.mode,
            difficulty=payload.difficulty,
            question_format=payload.question_format,
            selected_topic=payload.selected_topic,
            question_count=payload.question_count,
        )
    except (
        LLMConfigurationError,
        QuizInProgressError,
        QuizRateLimitError,
        QuizNoTextError,
        InsufficientContentError,
        QuizGenerationError,
    ) as exc:
        _handle_generation_error(exc)

    get_quiz_store().save_quiz(quiz)
    get_auth_store().record_activity(
        user_id=user.user_id,
        document_id=document.document_id,
        document_name=document.filename,
        activity_type="Generated Quiz",
        detail=f"{quiz.mode.value} • {quiz.total_questions} Qs ({quiz.difficulty.value})",
        activity_id=f"quizgen_{quiz.quiz_id}",
    )
    return _to_public_view(quiz)


@router.get("/{quiz_id}", response_model=QuizPublicResponse)
def get_quiz(
    quiz_id: str,
    user: UserPublic = Depends(require_authenticated_user),
) -> QuizPublicResponse:
    """Fetch quiz questions without exposing correct answers or explanations."""
    quiz = _get_owned_quiz(user.user_id, quiz_id)
    return _to_public_view(quiz)


@router.post("/{quiz_id}/submit", response_model=QuizResultsResponse)
def submit_quiz(
    quiz_id: str,
    payload: QuizSubmitRequest,
    user: UserPublic = Depends(require_authenticated_user),
) -> QuizResultsResponse:
    """Evaluate user responses, persist scores, and return topic-wise feedback."""
    quiz = _get_owned_quiz(user.user_id, quiz_id)
    try:
        updated_quiz, results = evaluate_quiz_submission(quiz, payload.answers)
    except QuizEvaluationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    get_quiz_store().save_quiz(updated_quiz)
    get_auth_store().record_activity(
        user_id=user.user_id,
        document_id=updated_quiz.document_id,
        document_name=updated_quiz.document_name,
        activity_type="Completed Quiz",
        detail=f"Score {results.score}/{results.total_questions} ({results.percentage:.0f}%)",
        activity_id=f"quizres_{updated_quiz.quiz_id}",
    )
    return results


@router.get("/{quiz_id}/results", response_model=QuizResultsResponse)
def get_quiz_results(
    quiz_id: str,
    user: UserPublic = Depends(require_authenticated_user),
) -> QuizResultsResponse:
    """Return full evaluation report and explanations for a submitted quiz."""
    quiz = _get_owned_quiz(user.user_id, quiz_id)
    try:
        return build_results_from_record(quiz)
    except QuizEvaluationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
