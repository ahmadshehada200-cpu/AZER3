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

## AZER Cyber Defense — التحليل الدفاعي بمساعدة الذكاء الاصطناعي

يوفر `POST /v1/security/scan` مراجعة سلبية لترويسات HTTPS، ثم يمرر نتائج الفحص المحدودة إلى OpenAI لشرح الأولويات وخطوات التقوية باللغة العربية. لا ينفّذ التحليل الذكي أي اتصالات إضافية بالهدف.

قبل الاستخدام، أضف إلى إعدادات الخادم المتغير `AZER_SECURITY_ALLOWED_HOSTS` بأسماء النطاقات التي تملكها أو لديك تصريح صريح لفحصها، مفصولة بفواصل. مثال: `example.com,www.example.com`. لا تضع بروتوكولاً أو مساراً أو منفذاً. يمنع الفاحص النطاقات غير المدرجة، والعناوين الخاصة/المحلية، ولا يتبع التحويلات.

مثال طلب:
```http
POST /v1/security/scan
Authorization: Bearer YOUR_AZER_API_TOKEN
Content-Type: application/json

{"host":"example.com"}
```

يعرض التقرير ترويسات مثل HSTS وCSP وX-Content-Type-Options وReferrer-Policy وPermissions-Policy، مع تحليل يشرح المخاطر المحتملة دون الادعاء بوجود استغلال مؤكد. هذه مراجعة تهيئة أولية وليست اختبار اختراق شاملاً. لا توجد إصلاحات تلقائية مفعلة؛ أي تعديل لاحق يحتاج مراجعة وموافقة.

**مهم:** هذه الإضافة ليست توزيعة Kali Linux كاملة ولا تشغّل أدوات Kali مثل Nmap أو Metasploit. خدمة AZER الحالية تعمل ببيئة Python على Render؛ نقلها إلى صورة Docker مبنية على Kali يحتاج تغييراً منفصلاً في بنية النشر ومراجعة موارد الخدمة حتى لا يتعطل المساعد الحالي.

هذه النسخة لا تزال MVP. Gmail والتقويم والصوت والإشعارات غير مفعّلة بعد. استخدم قرصاً دائماً أو PostgreSQL على Render لحفظ البيانات.
