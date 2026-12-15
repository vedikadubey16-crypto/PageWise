"""Topic-wise quiz performance calculations and weak-topic revision recommendations."""

from collections import defaultdict

from backend.models.quiz_schemas import (
    LearningAnalyticsResponse,
    QuestionReviewItem,
    QuizRecord,
    QuizStatus,
    QuizSummaryItem,
    TopicPerformance,
    WeakTopicRecommendation,
)

WEAK_TOPIC_THRESHOLD = 70.0


def compute_topic_performance(
    reviews: list[QuestionReviewItem],
) -> tuple[list[TopicPerformance], list[WeakTopicRecommendation]]:
    """Aggregate per-topic accuracy and identify weak topics requiring revision."""
    buckets: dict[str, dict[str, int | str]] = {}

    for item in reviews:
        topic_label = (item.topic or "General").strip()
        key = topic_label.lower()
        if key not in buckets:
            buckets[key] = {"label": topic_label, "attempted": 0, "correct": 0}
        buckets[key]["attempted"] = int(buckets[key]["attempted"]) + 1
        if item.is_correct:
            buckets[key]["correct"] = int(buckets[key]["correct"]) + 1

    topic_stats: list[TopicPerformance] = []
    weak_topics: list[WeakTopicRecommendation] = []

    for bucket in buckets.values():
        attempted = int(bucket["attempted"])
        correct = int(bucket["correct"])
        incorrect = attempted - correct
        accuracy = round((correct / attempted) * 100.0, 2) if attempted > 0 else 0.0
        is_weak = accuracy < WEAK_TOPIC_THRESHOLD
        label = str(bucket["label"])

        topic_stats.append(
            TopicPerformance(
                topic=label,
                questions_attempted=attempted,
                correct_answers=correct,
                incorrect_answers=incorrect,
                accuracy_percentage=accuracy,
                is_weak_topic=is_weak,
            )
        )

        if is_weak:
            weak_topics.append(
                WeakTopicRecommendation(
                    topic=label,
                    accuracy_percentage=accuracy,
                    recommendation=(
                        f"Revise '{label}' ({accuracy:.0f}% accuracy — missed "
                        f"{incorrect} of {attempted} question{'s' if attempted != 1 else ''})."
                    ),
                )
            )

    topic_stats.sort(key=lambda t: (-t.accuracy_percentage, t.topic.lower()))
    weak_topics.sort(key=lambda w: (w.accuracy_percentage, w.topic.lower()))
    return topic_stats, weak_topics


def compute_user_learning_analytics(
    quizzes: list[QuizRecord],
) -> LearningAnalyticsResponse:
    """Compute cumulative topic mastery and weak-topic recommendations across submitted quizzes."""
    submitted = [q for q in quizzes if q.status == QuizStatus.SUBMITTED]
    all_reviews: list[QuestionReviewItem] = []

    for quiz in submitted:
        for question in quiz.questions:
            user_ans = quiz.user_responses.get(question.question_id)
            is_correct = bool(
                user_ans and user_ans.lower() == question.correct_answer.lower()
            )
            all_reviews.append(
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

    topic_stats, weak_topics = compute_topic_performance(all_reviews)
    total_answered = len(all_reviews)
    total_correct = sum(1 for r in all_reviews if r.is_correct)
    overall_acc = (
        round((total_correct / total_answered) * 100.0, 2) if total_answered > 0 else 0.0
    )

    recent_items = [
        QuizSummaryItem(
            quiz_id=q.quiz_id,
            document_id=q.document_id,
            document_name=q.document_name,
            title=q.title,
            mode=q.mode,
            difficulty=q.difficulty,
            total_questions=q.total_questions,
            status=q.status,
            score=q.score,
            percentage=q.percentage,
            created_at=q.created_at,
            submitted_at=q.submitted_at,
        )
        for q in quizzes[:15]
    ]

    return LearningAnalyticsResponse(
        total_quizzes_taken=len(submitted),
        total_questions_answered=total_answered,
        overall_accuracy_percentage=overall_acc,
        topic_performance=topic_stats,
        weak_topics=weak_topics,
        recent_quizzes=recent_items,
    )
