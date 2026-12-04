import os, sqlite3, uuid
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from openai import OpenAI
from pydantic import BaseModel, Field
from backend.security import scan_https_headers
from backend.security_ai import analyze_security_report
load_dotenv()
from backend.bridge import router as bridge_router
from backend.panel import router as panel_router
DB_PATH=os.getenv('DATABASE_PATH','./azer.db')
TOKEN=os.getenv('AZER_API_TOKEN','')
MODEL=os.getenv('OPENAI_MODEL','gpt-4.1-mini')
KEY=os.getenv('OPENAI_API_KEY','')
client=OpenAI(api_key=KEY) if KEY else None
app=FastAPI(title='AZER API',version='1.3.0')
app.include_router(bridge_router)
app.include_router(panel_router)
INSTRUCTIONS='أنت AZER، مساعد تنفيذي شخصي يتحدث العربية بوضوح واحتراف. كن دقيقاً وعملياً. لا تدّعِ قراءة البريد أو التقويم أو تنفيذ إجراء خارجي ما لم تكن الأداة متصلة ونفّذت الإجراء فعلاً. لا تكشف الأسرار ولا تطلب إرسالها في المحادثة. قبل أي إجراء خارجي مؤثر اعرض ملخصاً واطلب موافقة صريحة. اذكر حدود قدراتك بصدق.'
class ChatRequest(BaseModel):
 message:str=Field(min_length=1,max_length=12000)
 conversation_id:Optional[str]=Field(default=None,max_length=100)
class ChatResponse(BaseModel):
 conversation_id:str
 response:str
class SecurityScanRequest(BaseModel):
 host:str=Field(min_length=1,max_length=253,description='Hostname only; must be configured in AZER_SECURITY_ALLOWED_HOSTS.')
def db():
 Path(DB_PATH).parent.mkdir(parents=True,exist_ok=True)
 c=sqlite3.connect(DB_PATH); c.execute('CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY, previous_response_id TEXT)'); c.commit(); return c
def auth(value):
 if not TOKEN: raise HTTPException(503,'Server authentication is not configured')
 if value != 'Bearer '+TOKEN: raise HTTPException(401,'Invalid or missing bearer token')
@app.get('/health')
def health(): return {'status':'ok','service':'AZER API','version':'1.3.0'}
@app.post('/v1/chat',response_model=ChatResponse)
def chat(body:ChatRequest,authorization:Optional[str]=Header(default=None)):
 auth(authorization)
 if client is None: raise HTTPException(503,'OPENAI_API_KEY is not configured')
 cid=body.conversation_id or str(uuid.uuid4()); c=db()
 try:
  row=c.execute('SELECT previous_response_id FROM conversations WHERE id=?',(cid,)).fetchone()
  args={'model':MODEL,'instructions':INSTRUCTIONS,'input':body.message}
  if row and row[0]: args['previous_response_id']=row[0]
  result=client.responses.create(**args); answer=(result.output_text or '').strip() or 'لم أتمكن من صياغة رد هذه المرة.'
  c.execute('INSERT INTO conversations(id,previous_response_id) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET previous_response_id=excluded.previous_response_id',(cid,result.id)); c.commit()
  return ChatResponse(conversation_id=cid,response=answer)
 except HTTPException: raise
 except Exception as exc: raise HTTPException(502,'AI request failed: '+type(exc).__name__)
 finally: c.close()
@app.post('/v1/security/scan')
def security_scan(body:SecurityScanRequest,authorization:Optional[str]=Header(default=None)):
 auth(authorization)
 try:
  report=scan_https_headers(body.host)
  report['ai_analysis']=analyze_security_report(report,api_key=KEY,model=MODEL)
  return report
 except ValueError as exc:
  raise HTTPException(400,str(exc))
