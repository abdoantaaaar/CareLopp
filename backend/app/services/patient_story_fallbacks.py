"""Reviewed emergency wording used only when dynamic GPT question generation fails.

The deterministic question policy deliberately contains no conversational scripts.
These short questions are a bounded safety fallback, never the normal generation path.
"""

from app.schemas.patient_story import FollowUpTopic


FOLLOWUP_FALLBACKS: dict[FollowUpTopic, str] = {
    "symptom_duration": "طب الأعراض دي بدأت معاك من إمتى تقريبًا؟",
    "symptom_progress": "تمام، الأعراض بتزيد ولا بتخف ولا ثابتة زي ما هي؟",
    "chronic_conditions": "طب عندك أي أمراض مزمنة بتتابع معاها؟",
    "current_medications": "بتاخد أي أدوية بشكل منتظم، حتى لو مش فاكر الاسم كامل؟",
    "medication_allergies": "عندك حساسية معروفة من أي دواء؟",
    "doctor_reported_instructions": "فاكر الدكتور قالك تعمل إيه أو ترجع تتابع إمتى؟",
    "visit_experience": "تمام، تقدر تحكيلي الزيارة نفسها مشت معاك إزاي؟",
    "doctor_reported_diagnosis": "فاكر الدكتور قالك إيه عن سبب الأعراض، حتى لو مش فاكر الكلام بالظبط؟",
    "doctor_reported_tests": "فاكر الدكتور طلب منك تحاليل إيه، لو كان طلب تحاليل؟",
    "doctor_reported_imaging": "فاكر الدكتور طلب منك أشعة إيه، لو كان طلب أشعة؟",
    "doctor_reported_medications": "فاكر الدكتور كتبلك علاج إيه، حتى لو مش فاكر الاسم كامل؟",
    "doctor_reported_follow_up": "فاكر الدكتور قالك ترجع تتابع إمتى أو تعمل إيه بعد الزيارة؟",
    "new_symptoms": "من وقت الزيارة ظهر عندك أي عرض جديد؟",
    "test_completion": "قدرت تعمل التحاليل أو الأشعة اللي الدكتور طلبها؟",
    "medication_adherence": "قدرت تاخد العلاج بالطريقة اللي الدكتور قالك عليها؟",
    "instruction_difficulties": "قابلك أي صعوبة في تنفيذ تعليمات الدكتور؟",
    "follow_up_attendance": "قدرت تروح ميعاد المتابعة، لو كان اتحدد لك ميعاد؟",
    "additional_concerns": "في أي حاجة تانية حصلت من وقت الزيارة وحابب تقولها؟",
}
