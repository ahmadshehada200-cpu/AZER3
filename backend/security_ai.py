"""AI-assisted interpretation of passive security findings."""
from __future__ import annotations

import json
from typing import Any

from openai import OpenAI


def analyze_security_report(report: dict[str, Any], *, api_key: str, model: str) -> dict[str, str]:
    """Explain already-collected passive findings; never initiate network activity."""
    if not api_key:
        return {
            "status": "unavailable",
            "message": "تحليل الذكاء الاصطناعي غير مفعّل: مفتاح OpenAI غير مضبوط على الخادم.",
        }
    client = OpenAI(api_key=api_key)
    safe_report = {
        "target": report.get("target"),
        "http_status": report.get("http_status"),
        "checks_performed": report.get("checks_performed"),
        "findings": report.get("findings", [])[:20],
        "limitations": report.get("limitations", [])[:5],
    }
    try:
        result = client.responses.create(
            model=model,
            instructions=(
                "أنت محلل أمن دفاعي. فسّر نتائج مراجعة ترويسات HTTPS السلبية فقط. "
                "لا تفترض وجود استغلال أو ثغرة مؤكدة. رتّب الأولويات، واشرح الأثر المحتمل "
                "والخطوات الدفاعية الآمنة. لا تقترح فحص أنظمة غير مصرح بها أو استغلالها. "
                "أجب بالعربية بإيجاز واذكر أن التقرير ليس اختبار اختراق شاملاً."
            ),
            input=json.dumps(safe_report, ensure_ascii=False),
        )
        return {
            "status": "ok",
            "summary": (result.output_text or "").strip()[:6000],
        }
    except Exception:
        return {
            "status": "error",
            "message": "تعذّر إنشاء التحليل الذكي حالياً؛ التقرير الأساسي متاح.",
        }
