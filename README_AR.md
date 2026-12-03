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

## AZER Cyber Defense — الفحص الدفاعي الأولي
أضيفت واجهة `POST /v1/security/scan` لفحص ترويسات الأمان عبر HTTPS بشكل سلبي وغير تدميري.

قبل استخدامها، أضف إلى إعدادات الخادم المتغير `AZER_SECURITY_ALLOWED_HOSTS` بأسماء النطاقات التي تملكها أو لديك تصريح صريح لفحصها، مفصولة بفواصل. مثال: `example.com,www.example.com`. لا تضع بروتوكولاً أو مساراً أو منفذاً. يمنع الفاحص النطاقات غير المدرجة، والعناوين الخاصة/المحلية، ولا يتبع التحويلات.

مثال طلب:
```http
POST /v1/security/scan
Authorization: Bearer YOUR_AZER_API_TOKEN
Content-Type: application/json

{"host":"example.com"}
```

يعرض التقرير ترويسات مثل HSTS وCSP وX-Content-Type-Options وReferrer-Policy وPermissions-Policy. هذه مراجعة تهيئة أولية وليست اختبار اختراق شاملاً، ولا تستغل الثغرات ولا تغيّر الهدف. لا توجد إصلاحات تلقائية مفعلة؛ أي تعديل لاحق يحتاج مراجعة وموافقة.

هذه النسخة لا تزال MVP. Gmail والتقويم والصوت والإشعارات غير مفعّلة بعد. استخدم قرصاً دائماً أو PostgreSQL على Render لحفظ البيانات.


## AZER Gaming Agent — مدرب PUBG Mobile
أضيفت واجهة `POST /v1/gaming/analyze` لتحليل لقطة شاشة واحدة باستخدام نموذج يدعم الصور.
- أرسل صورة بصيغة JPEG أو PNG أو WebP كـ Base64 ضمن `image_base64`.
- أرسل `mime_type` و`question` اختيارياً.
- الحد الأقصى لحجم الصورة 6 MB.
- تتطلب الواجهة `Authorization: Bearer YOUR_AZER_API_TOKEN` وتهيئة `OPENAI_API_KEY`.
- تقدم نصائح عن التمركز والغطاء والموارد وما يظهر في اللقطة. لا تتحكم باللعبة ولا تنفذ إدخالاً على الهاتف ولا توفر غشاً أو تجاوزاً لأنظمة مكافحة الغش.
