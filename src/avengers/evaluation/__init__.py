"""Role-specific performance evaluation and anti-gaming reputation engine."""

from .scorer import MIN_SAMPLE_FOR_BUDGET_REVIEW, ROLE_RUBRICS_V1, EvaluationEngine

__all__ = ["EvaluationEngine", "MIN_SAMPLE_FOR_BUDGET_REVIEW", "ROLE_RUBRICS_V1"]
