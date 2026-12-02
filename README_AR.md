# AZER — المساعد التنفيذي الشخصي

نسخة MVP: تطبيق Android بلغة Java وخادم FastAPI مع OpenAI Responses API.

## تشغيل الخادم
1. ثبّت Python 3.11+.
2. نفّذ `pip install -r requirements.txt`.
3. انسخ `.env.example` إلى `.env` وأدخل `OPENAI_API_KEY` و`AZER_API_TOKEN`.
4. شغّل `uvicorn backend.main:app --host 0.0.0.0 --port 8000`.
5. اختبر `/health`.

## Render
اربط المستودع في Render كـ Blueprint، ثم أضف الأسرار في Environment. لا ترفع ملف `.env` أو أي مفتاح إلى GitHub.

## Android
افتح مجلد `android` في Android Studio، نفّذ Gradle Sync، ثم شغّل التطبيق وأدخل رابط HTTPS ورمز AZER.

هذه النسخة تدعم المحادثة فقط. Gmail والتقويم والصوت والإشعارات غير مفعّلة بعد. استخدم قرصاً دائماً أو PostgreSQL على Render لحفظ البيانات.