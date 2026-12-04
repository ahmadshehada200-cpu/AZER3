"""Password-protected, same-origin web control panel for the narrow AZER bridge."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from collections import defaultdict, deque
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from backend import bridge

router = APIRouter(tags=["AZER Control"])
COOKIE_NAME = "azer_control_session"
SESSION_SECONDS = 8 * 60 * 60
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 5
_login_failures = {}
MAX_TRACKED_LOGIN_IPS = 2048

ACTIONS = {
    "whoami": "هوية المستخدم",
    "pwd": "المجلد الحالي",
    "system_info": "معلومات النظام",
    "storage": "مساحة التخزين",
    "lab_tree": "عرض شجرة مجلد المختبر",
}


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


def _login_bucket(ip: str, now: float):
    # Prune stale entries globally and cap unique client keys to bound memory use.
    for key, bucket in list(_login_failures.items()):
        while bucket and now - bucket[0] > LOGIN_WINDOW_SECONDS:
            bucket.popleft()
        if not bucket:
            _login_failures.pop(key, None)
    if ip not in _login_failures and len(_login_failures) >= MAX_TRACKED_LOGIN_IPS:
        oldest_key = next(iter(_login_failures), None)
        if oldest_key is not None:
            _login_failures.pop(oldest_key, None)
    return _login_failures.setdefault(ip, deque())


def _secrets():
    password = os.getenv("AZER_PANEL_PASSWORD", "")
    admin_token = os.getenv("AZER_BRIDGE_ADMIN_TOKEN", "")
    if not password or not admin_token:
        raise HTTPException(503, "لوحة التحكم غير مهيأة على الخادم")
    key = hmac.new(password.encode(), admin_token.encode(), hashlib.sha256).digest()
    return password, admin_token, key


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _new_session():
    _, _, key = _secrets()
    csrf = secrets.token_urlsafe(24)
    payload = f"{int(time.time())}|{csrf}".encode()
    encoded = _b64(payload)
    signature = _b64(hmac.new(key, encoded.encode(), hashlib.sha256).digest())
    return f"{encoded}.{signature}", csrf


def _session(request: Request):
    _, _, key = _secrets()
    value = request.cookies.get(COOKIE_NAME, "")
    try:
        encoded, supplied_sig = value.split(".", 1)
        expected = _b64(hmac.new(key, encoded.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(supplied_sig, expected):
            return None
        payload = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
        stamp, csrf = payload.split("|", 1)
        age = int(time.time()) - int(stamp)
        if age < 0 or age > SESSION_SECONDS or not csrf:
            return None
        return csrf
    except (ValueError, TypeError, UnicodeError):
        return None


def _same_origin(request: Request):
    origin = request.headers.get("origin")
    host = request.headers.get("host", "")
    if not origin:
        raise HTTPException(403, "Origin header required")
    parsed = urlsplit(origin)
    if parsed.scheme != "https" or not parsed.netloc or parsed.netloc.lower() != host.lower():
        raise HTTPException(403, "Cross-origin request rejected")


def _require_csrf(request: Request):
    csrf = _session(request)
    if not csrf:
        raise HTTPException(401, "انتهت الجلسة؛ سجّل الدخول مجدداً")
    supplied = request.headers.get("x-azer-csrf", "")
    if not supplied or not hmac.compare_digest(supplied, csrf):
        raise HTTPException(403, "رمز حماية الطلب غير صالح")
    return csrf


def _headers(response: Response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"


@router.get("/control", response_class=HTMLResponse)
def control_page(request: Request):
    csrf = _session(request)
    nonce = secrets.token_urlsafe(18)
    if csrf:
        page = _dashboard(csrf, nonce)
    else:
        page = _login_page(nonce)
    response = HTMLResponse(page)
    _headers(response)
    response.headers["Content-Security-Policy"] = (
        f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; "
        "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    return response


@router.post("/control/api/login")
def login(body: LoginRequest, request: Request, response: Response):
    _same_origin(request)
    password, _, _ = _secrets()
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    failures = _login_bucket(ip, now)
    if len(failures) >= LOGIN_MAX_FAILURES:
        raise HTTPException(429, "محاولات كثيرة؛ انتظر 15 دقيقة")
    if not hmac.compare_digest(body.password, password):
        failures.append(now)
        raise HTTPException(401, "كلمة المرور غير صحيحة")
    failures.clear()
    cookie, _ = _new_session()
    response.set_cookie(
        COOKIE_NAME, cookie, max_age=SESSION_SECONDS, httponly=True,
        secure=True, samesite="strict", path="/control"
    )
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@router.post("/control/api/logout")
def logout(request: Request, response: Response):
    _same_origin(request)
    _require_csrf(request)
    response.delete_cookie(COOKIE_NAME, path="/control", secure=True, httponly=True, samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@router.post("/control/api/commands")
def create_command(body: bridge.CommandRequest, request: Request, response: Response):
    _same_origin(request)
    _require_csrf(request)
    _, admin_token, _ = _secrets()
    # Calls the existing narrow allowlisted bridge handler; no shell or arbitrary command path.
    result = bridge.enqueue_command(body, authorization=f"Bearer {admin_token}")
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("/control/api/commands/{command_id}")
def get_command(command_id: str, request: Request, response: Response):
    if not _session(request):
        raise HTTPException(401, "انتهت الجلسة؛ سجّل الدخول مجدداً")
    _, admin_token, _ = _secrets()
    result = bridge.command_status(command_id, authorization=f"Bearer {admin_token}")
    response.headers["Cache-Control"] = "no-store"
    return result


def _login_page(nonce: str) -> str:
    return """<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AZER Control — تسجيل الدخول</title><style>
*{box-sizing:border-box}body{margin:0;background:#0b1020;color:#edf2ff;font:16px system-ui;min-height:100vh;display:grid;place-items:center;padding:20px}
main{width:min(420px,100%);background:#151d32;border:1px solid #2b3857;border-radius:18px;padding:28px}
h1{margin:0 0 8px;font-size:28px}p{color:#aab7d1;line-height:1.7}label{display:block;margin:22px 0 8px}
input,button{width:100%;padding:13px;border-radius:10px;font:inherit}input{background:#0b1020;color:white;border:1px solid #405071}
button{margin-top:14px;background:#dce7ff;color:#10182a;border:0;font-weight:700;cursor:pointer}
#msg{min-height:24px;color:#ffb6b6}</style><main><h1>AZER Control</h1><p>لوحة التحكم الخاصة بجسر AZER. سجّل الدخول للمتابعة.</p>
<form id="login"><label for="password">كلمة مرور اللوحة</label><input id="password" type="password" autocomplete="current-password" required maxlength="256"><button>تسجيل الدخول</button></form><p id="msg" role="alert"></p></main>
<script nonce="NONCE">const form=document.querySelector('#login');form.addEventListener('submit',async e=>{e.preventDefault();const msg=document.querySelector('#msg');msg.textContent='جارٍ التحقق…';try{const r=await fetch('/control/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:document.querySelector('#password').value})});const d=await r.json();if(!r.ok)throw Error(d.detail||'تعذر تسجيل الدخول');location.href='/control'}catch(x){msg.textContent=x.message}});</script></html>""".replace("NONCE", nonce)


def _dashboard(csrf: str, nonce: str) -> str:
    csrf_json = json.dumps(csrf)
    actions_json = json.dumps(ACTIONS, ensure_ascii=False)
    page = r"""<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AZER Control</title><style>
*{box-sizing:border-box}body{margin:0;background:#0b1020;color:#edf2ff;font:16px system-ui;padding:20px}
main{max-width:760px;margin:24px auto}.top,.panel{background:#151d32;border:1px solid #2b3857;border-radius:16px;padding:20px;margin-bottom:16px}
.top{display:flex;justify-content:space-between;gap:12px;align-items:center}h1{margin:0;font-size:26px}h2{font-size:18px;margin-top:0}
p{color:#aab7d1;line-height:1.7}label{display:block;margin:14px 0 7px}
select,input,button{font:inherit;border-radius:10px;padding:12px;width:100%}
select,input{background:#0b1020;color:white;border:1px solid #405071}
button{background:#dce7ff;color:#10182a;border:0;font-weight:700;cursor:pointer}
button.secondary{width:auto;background:#293652;color:#edf2ff;padding:10px 14px}
.actions{display:flex;gap:10px;flex-wrap:wrap}.actions button{flex:1}
#msg{min-height:24px;color:#ffd28a}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#080d19;padding:14px;border-radius:10px;max-height:360px;overflow:auto;color:#d9e4ff}
.small{font-size:13px;color:#91a2c2}.status{font-weight:700;color:#b9d4ff}
</style><main><section class="top"><div><h1>AZER Control</h1><p>اتصال الجسر: android-termux-1</p></div><button class="secondary" id="logout">خروج</button></section>
<section class="panel"><h2>طلب تشخيص جديد</h2><p>الأوامر أدناه للقراءة والتشخيص فقط. سيطلب تطبيق Termux موافقة ثانية بكتابة YES قبل تنفيذ كل أمر.</p>
<label for="action">الأمر</label><select id="action"></select><label for="reason">سبب الطلب</label><input id="reason" maxlength="300" value="فحص تشخيصي بطلب المستخدم">
<button id="send">طلب الأمر</button><p id="msg" role="status"></p></section>
<section class="panel"><h2>حالة الأمر</h2><label for="command">معرّف الأمر</label><input id="command" placeholder="سيظهر هنا بعد إرسال الطلب"><div class="actions"><button id="refresh" class="secondary">تحديث الحالة</button></div><p id="state" class="status">لا يوجد أمر محدد.</p><pre id="output">لا توجد نتائج بعد.</pre><p class="small">قد تضيع الطلبات إذا أعاد خادم Render المجاني التشغيل؛ لا تعتمد على اللوحة كسجل دائم.</p></section></main>
<script nonce="NONCE">
const CSRF=CSRF_VALUE, ACTIONS=ACTIONS_VALUE;
const action=document.querySelector('#action'), msg=document.querySelector('#msg'), command=document.querySelector('#command'), state=document.querySelector('#state'), output=document.querySelector('#output');
for(const [key,label] of Object.entries(ACTIONS)){const o=document.createElement('option');o.value=key;o.textContent=label;action.append(o)}
async function api(url,opts={}){opts.headers={...(opts.headers||{}),'X-AZER-CSRF':CSRF};const r=await fetch(url,opts);let d={};try{d=await r.json()}catch{}if(!r.ok)throw Error(d.detail||'حدث خطأ في الطلب');return d}
document.querySelector('#send').onclick=async()=>{const reason=document.querySelector('#reason').value.trim();if(reason.length<3){msg.textContent='اكتب سبباً واضحاً.';return}if(!confirm('هل توافق على إرسال طلب التشخيص إلى هاتفك؟ سيطلب Termux موافقة ثانية قبل التنفيذ.'))return;msg.textContent='جارٍ إرسال الطلب…';try{const d=await api('/control/api/commands',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:action.value,reason,device_id:'android-termux-1'})});command.value=d.command_id;msg.textContent='تم وضع الطلب في الانتظار.';await refresh()}catch(e){msg.textContent=e.message}};
async function refresh(){const id=command.value.trim();if(!id){state.textContent='أدخل معرّف الأمر أولاً.';return}try{const d=await api('/control/api/commands/'+encodeURIComponent(id));state.textContent='الحالة: '+d.state+' — الأمر: '+(ACTIONS[d.action]||d.action);output.textContent=d.output||'لا توجد نتيجة بعد.'}catch(e){state.textContent=e.message}}
document.querySelector('#refresh').onclick=refresh;
document.querySelector('#logout').onclick=async()=>{try{await api('/control/api/logout',{method:'POST'});location.href='/control'}catch(e){msg.textContent=e.message}};
</script></html>"""
    return page.replace("NONCE", nonce).replace("CSRF_VALUE", csrf_json).replace("ACTIONS_VALUE", actions_json)
