# EngagementLab

موقع محاكاة مستقل بيقرأ ملف إكسل فيه 5000 مستخدم تجريبي، وبنزّل لايكاتهم وكومنتاتهم على **بوست تجريبي داخل نفس الموقع**، وبيعرض التقدّم والنتائج مباشرة.

> ما في ولا تفاعل بيوصل لـ Padlet. الكود اللي بيحكي مع Padlet بيقرأ بس (GET)، وما فيه أي دالة بتنشر أو بتعمل لايك أو كومنت.

## التشغيل على جهازك (Windows / Mac)

```bash
cd EngagementLab
python -m venv venv
# Windows:  venv\Scripts\activate      Mac/Linux:  source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env        # Mac/Linux: cp .env.example .env
python app.py
```
افتح المتصفح على `http://localhost:8080`.

1. **استيراد وفحص**: بيقرأ `users.xlsx` وبيفحص الشيت والأعمدة والأرقام المكررة.
2. **Start / Stop / Reset**: لتشغيل المحاكاة أو إيقافها أو مسحها.
3. **البوست التجريبي** (`/post`): العدّاد والكومنتات بيتحدّثوا كل ثانية ونص.
4. **تحميل النتائج**: `results.csv` (بيفتح بالإكسل) و `summary.json`.

## ملف `.env`

| المتغير | معناه |
|---|---|
| `PADLET_API_KEY` | مفتاحك من إعدادات Padlet ← Developer. بيُستخدم للقراءة فقط وما بينطبع بأي مكان |
| `PADLET_BOARD_ID` | الجزء الأخير من رابط البورد بعد آخر شرطة. لرابطك هو غالباً `s025zij1cb40xsnl01q4` |
| `PADLET_POST_ID` | الجزء بعد `/wish/` بالرابط. لرابطك هو `O7A9QmRV5L8EZ6x3` |
| `EXCEL_FILE` | اسم ملف الإكسل جنب `app.py` |
| `PORT` | رقم المنفذ (8080) |
| `POST_TITLE` | العنوان اللي بيظهر على البوست التجريبي |
| `SIM_BATCH_SIZE` / `SIM_DELAY_SECONDS` | كم مستخدم بكل دفعة، وكم ثانية بين الدفعات (السرعة) |
| `N8N_TOKEN` | كلمة سر طويلة بتخترعها، وبتحط نفسها بـ n8n |

ملف `.env` موجود بـ `.gitignore`، يعني ما بيترفع على GitHub.

## الاختبارات
```bash
python -m pytest -q
```

## n8n
شوف `n8n/engagementlab_workflow.json`. الشرح الكامل لكل نود موجود بالأسفل.

نقطة الاستقبال: `POST /api/n8n/engagement`
- الهيدر: `X-API-Token: <N8N_TOKEN>`
- البودي: `{"items": [ {صف من الإكسل}, ... ]}` (لحد 1000 صف بالطلب). بيقبل أسماء الأعمدة العربية زي ما هي بالإكسل، أو `user_id, name, like, comment_flag, comment_text`.
- اللايك المكرر لنفس المستخدم بيتمنع وبينحسب بـ `duplicates`.

### شرح الـ Workflow نود نود
1. **Manual Trigger**: زر التشغيل. ما بصير إشي إلا لما تكبس "Execute workflow".
2. **Read Excel File** (Read/Write Files from Disk): بيقرأ ملف الإكسل من جهاز n8n كملف خام. لو n8n على Docker، حط الملف بالمجلد المربوط (مثلاً `/files/users.xlsx`).
3. **Extract From File** (نوع XLSX): بيحوّل الملف لصفوف. اسم الشيت `بيانات تجريبية`، والـ Range `A2:G5002` عشان يبلّش من صف العناوين. بيطلع 5000 item، كل item صف.
4. **Loop Over Items**: بيقسم الـ 5000 لدفعات كل وحدة 100 صف. مخرج `loop` بيروح للشغل، ومخرج `done` بيشتغل لما يخلصوا كلهم.
5. **Build Batch** (Code): بيجمع الـ 100 صف بطلب واحد `{items:[...]}`. هيك بنبعت 50 طلب بدل 5000.
6. **Send to EngagementLab** (HTTP Request): بيبعت الدفعة لموقعنا مع التوكن. الرد بيقلك كم لايك وكومنت انضافوا وكم مكرر.
7. **Wait 1s**: استراحة ثانية بين الدفعات عشان تشوف العداد يطلع على البوست التجريبي، وبعدين بيرجع للخطوة 4.

## النشر أونلاين (Render.com، فيه خطة مجانية)
1. ارفع المجلد على GitHub (بدون `.env`).
2. على Render: New ← Web Service ← اختار الريبو.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn -w 1 --threads 8 -b 0.0.0.0:$PORT app:app`
   (لازم worker واحد بس، لأنه المحاكاة شغالة بثريد جوا العملية.)
5. من Environment ضيف نفس متغيرات `.env` (المفتاح والتوكن هون، مش بالكود).
6. ارفع `users.xlsx` مع الكود، أو استعمل زر الرفع من لوحة التحكم.
7. بعد النشر حط رابط الموقع بـ n8n مكان `http://localhost:8080`.

ملاحظة: على الخطط المجانية قاعدة SQLite بتنمسح لما السيرفر يعيد التشغيل. هذا مش مشكلة للمحاكاة، بس اعمل Import من جديد.

نفس الخطوات بتمشي على Railway و PythonAnywhere (بـ PythonAnywhere بتحدد `app` كـ WSGI application).
