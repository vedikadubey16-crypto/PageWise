"""Pydantic schemas for PDF-grounded Quiz Generation, Evaluation, and Learning Analytics."""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class QuizMode(str, Enum):
    """Supported quiz generation modes."""

    QUICK = "quick"
    TOPIC_WISE = "topic_wise"
    PRACTICE = "practice"


class QuizDifficulty(str, Enum):
    """Supported difficulty levels."""

    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class QuestionFormat(str, Enum):
    """Supported question formats."""

    MCQ = "mcq"
    TRUE_FALSE = "true_false"
    MIXED = "mixed"


class QuestionType(str, Enum):
    """Individual question type."""

    MCQ = "mcq"
    TRUE_FALSE = "true_false"


class QuizStatus(str, Enum):
    """Lifecycle status of a quiz attempt."""

    PENDING = "pending"
    SUBMITTED = "submitted"


class QuizQuestionFull(BaseModel):
    """Internal stored quiz question including answer key and explanation."""

    question_id: str
    question_text: str
    question_type: QuestionType
    options: list[str]
    correct_answer: str
    explanation: str
    topic: str
    page_number: Optional[int] = None


class QuizQuestionPublic(BaseModel):
    """Question view exposed before submission (never exposes correct_answer or explanation)."""

    question_id: str
    question_text: str
    question_type: QuestionType
    options: list[str]
    topic: str
    page_number: Optional[int] = None


class QuizRecord(BaseModel):
    """Persisted quiz record bound to a single authenticated user and document."""

    quiz_id: str
    user_id: str
    document_id: str
    document_name: str
    title: str
    mode: QuizMode
    difficulty: QuizDifficulty
    question_format: QuestionFormat
    selected_topic: Optional[str] = None
    questions: list[QuizQuestionFull]
    user_responses: dict[str, str] = Field(default_factory=dict)
    score: Optional[int] = None
    correct_count: Optional[int] = None
    incorrect_count: Optional[int] = None
    total_questions: int
    percentage: Optional[float] = None
    status: QuizStatus = QuizStatus.PENDING
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    submitted_at: Optional[datetime] = None


class GenerateQuizRequest(BaseModel):
    """Request payload to generate a PDF-grounded quiz."""

    document_id: str = Field(..., min_length=1, max_length=128)
    mode: QuizMode = QuizMode.QUICK
    difficulty: QuizDifficulty = QuizDifficulty.MEDIUM
    question_format: QuestionFormat = QuestionFormat.MCQ
    selected_topic: Optional[str] = Field(default=None, max_length=200)
    question_count: Optional[int] = Field(default=None, ge=5, le=20)


class QuizPublicResponse(BaseModel):
    """Quiz payload safe to return before submission (answer key stripped)."""

    quiz_id: str
    document_id: str
    document_name: str
    title: str
    mode: QuizMode
    difficulty: QuizDifficulty
    question_format: QuestionFormat
    selected_topic: Optional[str] = None
    total_questions: int
    status: QuizStatus
    created_at: datetime
    questions: list[QuizQuestionPublic]


class QuizSubmitRequest(BaseModel):
    """Submitted user answers mapped by question_id."""

    answers: dict[str, str] = Field(..., min_length=1)


class QuestionReviewItem(BaseModel):
    """Post-submission per-question breakdown with explanation."""

    question_id: str
    question_text: str
    question_type: QuestionType
    options: list[str]
    user_answer: Optional[str] = None
    correct_answer: str
    is_correct: bool
    explanation: str
    topic: str
    page_number: Optional[int] = None


class TopicPerformance(BaseModel):
    """Topic-level accuracy statistics."""

    topic: str
    questions_attempted: int
    correct_answers: int
    incorrect_answers: int
    accuracy_percentage: float
    is_weak_topic: bool


class WeakTopicRecommendation(BaseModel):
    """Revision recommendation for a low-accuracy topic."""

    topic: str
    accuracy_percentage: float
    recommendation: str


class QuizResultsResponse(BaseModel):
    """Full evaluation report returned only after submission."""

    quiz_id: str
    document_id: str
    document_name: str
    title: str
    mode: QuizMode
    difficulty: QuizDifficulty
    total_questions: int
    score: int
    correct_answers: int
    incorrect_answers: int
    percentage: float
    submitted_at: datetime
    topic_performance: list[TopicPerformance]
    weak_topics: list[WeakTopicRecommendation]
    question_reviews: list[QuestionReviewItem]


class QuizTopicsResponse(BaseModel):
    """Topics discovered from an uploaded PDF for Topic-Wise Quiz mode."""

    document_id: str
    document_name: str
    topics: list[str]


class QuizSummaryItem(BaseModel):
    """Compact summary item for listing user quizzes."""

    quiz_id: str
    document_id: str
    document_name: str
    title: str
    mode: QuizMode
    difficulty: QuizDifficulty
    total_questions: int
    status: QuizStatus
    score: Optional[int] = None
    percentage: Optional[float] = None
    created_at: datetime
    submitted_at: Optional[datetime] = None


class LearningAnalyticsResponse(BaseModel):
    """Aggregated topic-wise learning analytics across submitted quizzes."""

    total_quizzes_taken: int
    total_questions_answered: int
    overall_accuracy_percentage: float
    topic_performance: list[TopicPerformance]
    weak_topics: list[WeakTopicRecommendation]
    recent_quizzes: list[QuizSummaryItem]
