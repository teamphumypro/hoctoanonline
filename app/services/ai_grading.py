import os
from typing import Dict, Any

AI_GRADING_ENABLED = os.getenv("AI_GRADING_ENABLED", "false").lower() == "true"

def grade_essay(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not AI_GRADING_ENABLED:
        return {
            "enabled": False,
            "status": "manual_required",
            "message": "AI grading đang tắt. Giáo viên cần chấm câu tự luận.",
        }

    # Adapter để tích hợp OpenAI hoặc nhà cung cấp AI sau này.
    # Không gọi API khi chưa có cấu hình và sự đồng ý của người dùng.
    return {
        "enabled": True,
        "status": "not_configured",
        "message": "AI grading đã bật nhưng chưa cấu hình provider.",
    }
