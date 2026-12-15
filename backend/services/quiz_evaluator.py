"""Quiz evaluation service validating answers and scoring submitted quizzes."""

from datetime import datetime, timezone

from backend.models.quiz_schemas import (
    QuestionReviewItem,
    QuizRecord,
    QuizResultsResponse,
    QuizStatus,
)
from backend.services.learning_analytics import compute_topic_performance


class QuizEvaluationError(ValueError):
    """Raised when quiz submission is empty, invalid, or duplicated."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def evaluate_quiz_submission(
    quiz: QuizRecord, answers: dict[str, str]
) -> tuple[QuizRecord, QuizResultsResponse]:
    """Validate and grade user responses, updating the QuizRecord."""
    if quiz.status == QuizStatus.SUBMITTED:
        raise QuizEvaluationError(
            "This quiz has already been submitted.", status_code=409
        )

    if not answers:
        raise QuizEvaluationError(
            "Quiz submission cannot be empty. Please answer all questions.",
            status_code=400,
        )

    expected_ids = {q.question_id for q in quiz.questions}
    cleaned_answers: dict[str, str] = {}
    for qid, val in answers.items():
        if qid not in expected_ids:
            raise QuizEvaluationError(
                f"Unknown question ID in submission: {qid}", status_code=400
            )
        ans_str = str(val or "").strip()
        if ans_str:
            cleaned_answers[qid] = ans_str

    missing = [q.question_id for q in quiz.questions if q.question_id not in cleaned_answers]
    if missing:
        raise QuizEvaluationError(
            f"Please answer all questions before submitting ({len(missing)} remaining).",
            status_code=400,
        )

    correct_count = 0
    reviews: list[QuestionReviewItem] = []

    for question in quiz.questions:
        user_ans_raw = cleaned_answers[question.question_id]
        matched_option = next(
            (opt for opt in question.options if opt.lower() == user_ans_raw.lower()),
            None,
        )
        if matched_option is None:
            raise QuizEvaluationError(
                f"Invalid option '{user_ans_raw}' for question {question.question_id}.",
                status_code=400,
            )

        is_correct = matched_option.lower() == question.correct_answer.lower()
        if is_correct:
            correct_count += 1

        reviews.append(
            QuestionReviewItem(
                question_id=question.question_id,
                question_text=question.question_text,
                question_type=question.question_type,
                options=question.options,
                user_answer=matched_option,
                correct_answer=question.correct_answer,
                is_correct=is_correct,
                explanation=question.explanation,
                topic=question.topic,
                page_number=question.page_number,
            )
        )

    total = len(quiz.questions)
    incorrect_count = total - correct_count
    percentage = round((correct_count / total) * 100.0, 2) if total > 0 else 0.0
    submitted_at = datetime.now(timezone.utc)

    updated_quiz = quiz.model_copy(
        update={
            "user_responses": cleaned_answers,
            "score": correct_count,
            "correct_count": correct_count,
            "incorrect_count": incorrect_count,
            "percentage": percentage,
            "status": QuizStatus.SUBMITTED,
            "submitted_at": submitted_at,
        }
    )

    topic_perf, weak_topics = compute_topic_performance(reviews)
    results = QuizResultsResponse(
        quiz_id=updated_quiz.quiz_id,
        document_id=updated_quiz.document_id,
        document_name=updated_quiz.document_name,
        title=updated_quiz.title,
        mode=updated_quiz.mode,
        difficulty=updated_quiz.difficulty,
        total_questions=total,
        score=correct_count,
        correct_answers=correct_count,
        incorrect_answers=incorrect_count,
        percentage=percentage,
        submitted_at=submitted_at,
        topic_performance=topic_perf,
        weak_topics=weak_topics,
        question_reviews=reviews,
    )
    return updated_quiz, results


def build_results_from_record(quiz: QuizRecord) -> QuizResultsResponse:
    """Reconstruct QuizResultsResponse from an already-submitted QuizRecord."""
    if quiz.status != QuizStatus.SUBMITTED or quiz.submitted_at is None:
        raise QuizEvaluationError(
            "Results are not available until the quiz has been submitted.",
            status_code=409,
        )

    reviews: list[QuestionReviewItem] = []
    for question in quiz.questions:
        user_ans = quiz.user_responses.get(question.question_id)
        is_correct = bool(
            user_ans and user_ans.lower() == question.correct_answer.lower()
        )
        reviews.append(
            QuestionReviewItem(
                question_id=question.question_id,
                question_text=question.question_text,
                question_type=question.question_type,
                options=question.options,
                user_answer=user_ans,
                correct_answer=question.correct_answer,
                is_correct=is_correct,
                explanation=question.explanation,
                topic=question.topic,
                page_number=question.page_number,
            )
        )

    topic_perf, weak_topics = compute_topic_performance(reviews)
    total = len(quiz.questions)
    correct_count = quiz.correct_count if quiz.correct_count is not None else 0
    incorrect_count = (
        quiz.incorrect_count if quiz.incorrect_count is not None else total - correct_count
    )
    percentage = (
        quiz.percentage
        if quiz.percentage is not None
        else (round((correct_count / total) * 100.0, 2) if total else 0.0)
    )

    return QuizResultsResponse(
        quiz_id=quiz.quiz_id,
        document_id=quiz.document_id,
        document_name=quiz.document_name,
        title=quiz.title,
        mode=quiz.mode,
        difficulty=quiz.difficulty,
        total_questions=total,
        score=quiz.score if quiz.score is not None else correct_count,
        correct_answers=correct_count,
        incorrect_answers=incorrect_count,
        percentage=percentage,
        submitted_at=quiz.submitted_at,
        topic_performance=topic_perf,
        weak_topics=weak_topics,
        question_reviews=reviews,
    )
