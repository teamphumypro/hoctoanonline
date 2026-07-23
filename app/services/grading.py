from typing import Any, Dict, List

def normalize(value: Any) -> str:
    return str(value or "").strip().lower().replace(" ", "")

def grade_questions(questions: List[Dict[str, Any]], answers: Dict[str, Any]) -> Dict[str, Any]:
    score = 0.0
    max_score = 0.0
    details = []

    for question in questions:
        question_id = str(question.get("id"))
        points = float(question.get("points", 1) or 1)
        max_score += points

        question_type = question.get("type")
        expected = question.get("answer")
        actual = answers.get(question_id)
        earned = 0.0
        status = "manual"

        if question_type in {"multiple_choice", "true_false", "fill_blank"}:
            status = "correct" if normalize(actual) == normalize(expected) else "incorrect"
            if status == "correct":
                earned = points

        score += earned
        details.append({
            "question_id": question_id,
            "earned": earned,
            "max": points,
            "status": status,
        })

    return {"score": score, "max_score": max_score, "details": details}
