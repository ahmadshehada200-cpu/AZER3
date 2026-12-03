import os, sqlite3, uuid, base64, binascii
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from openai import OpenAI
from pydantic import BaseModel, Field
from backend.security import scan_https_headers

load_dotenv()
DB_PATH=os.getenv('DATABASE_PATH','./azer.db')
TOKEN=os.getenv('AZER_API_TOKEN','')
MODEL=os.getenv('OPENAI_MODEL','gpt-4.1-mini')
KEY=os.getenv('OPENAI_API_KEY','')
client=OpenAI(api_key=KEY) if KEY else None
app=FastAPI(title='AZER API',version='1.1.0')
INSTRUCTIONS='أنت AZER، مساعد تنفيذي شخصي يتحدث العربية بوضوح واحتراف. كن دقيقاً وعملياً. لا تدّعِ قراءة البريد أو التقويم أو تنفيذ إجراء خارجي ما لم تكن الأداة متصلة ونفّذت الإجراء فعلاً. لا تكشف الأسرار ولا تطلب إرسالها في المحادثة. قبل أي إجراء خارجي مؤثر اعرض ملخصاً واطلب موافقة صريحة. اذكر حدود قدراتك بصدق.'
class ChatRequest(BaseModel):
 message:str=Field(min_length=1,max_length=12000)
 conversation_id:Optional[str]=Field(default=None,max_length=100)
class ChatResponse(BaseModel):
 conversation_id:str
 response:str
class SecurityScanRequest(BaseModel):
 host:str=Field(min_length=1,max_length=253,description='Hostname only; must be configured in AZER_SECURITY_ALLOWED_HOSTS.')
class GamingAnalyzeRequest(BaseModel):
 image_base64:str=Field(min_length=1,max_length=8500000)
 mime_type:str=Field(default='image/jpeg',pattern='^(image/jpeg|image/png|image/webp)
def db():
 Path(DB_PATH).parent.mkdir(parents=True,exist_ok=True)
 c=sqlite3.connect(DB_PATH); c.execute('CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY, previous_response_id TEXT)'); c.commit(); return c
def auth(value):
 if not TOKEN: raise HTTPException(503,'Server authentication is not configured')
 if value != 'Bearer '+TOKEN: raise HTTPException(401,'Invalid or missing bearer token')
@app.get('/health')
def health(): return {'status':'ok','service':'AZER API'}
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
  return scan_https_headers(body.host)
 except ValueError as exc:
  raise HTTPException(400,str(exc))
)
 question:str=Field(default='حلّل لقطة اللعب واقترح أفضل خطوة آمنة تالية.',max_length=1500)
def db():
 Path(DB_PATH).parent.mkdir(parents=True,exist_ok=True)
 c=sqlite3.connect(DB_PATH); c.execute('CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY, previous_response_id TEXT)'); c.commit(); return c
def auth(value):
 if not TOKEN: raise HTTPException(503,'Server authentication is not configured')
 if value != 'Bearer '+TOKEN: raise HTTPException(401,'Invalid or missing bearer token')
@app.get('/health')
def health(): return {'status':'ok','service':'AZER API'}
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
  return scan_https_headers(body.host)
 except ValueError as exc:
  raise HTTPException(400,str(exc))


@app.post('/v1/gaming/analyze')
def gaming_analyze(body:GamingAnalyzeRequest,authorization:Optional[str]=Header(default=None)):
 auth(authorization)
 if client is None: raise HTTPException(503,'OPENAI_API_KEY is not configured')
 try:
  image_bytes=base64.b64decode(body.image_base64,validate=True)
 except (binascii.Error,ValueError):
  raise HTTPException(400,'Invalid base64 image')
 if len(image_bytes)>6*1024*1024:
  raise HTTPException(413,'Image exceeds 6 MB limit')
 data_url='data:'+body.mime_type+';base64,'+base64.b64encode(image_bytes).decode('ascii')
 gaming_instructions='أنت AZER Gaming Coach لمساعدة اللاعب في PUBG Mobile. حلّل ما يظهر فعلاً في لقطة الشاشة فقط، وميّز بين المؤكد والمحتمل. قدّم نصائح تكتيكية عادلة حول التمركز والغطاء والموارد والوعي بالخريطة. لا تدّعِ رؤية عناصر غير واضحة، ولا توجّه إلى الغش أو استغلال الثغرات أو تجاوز أنظمة مكافحة الغش. لا تتحكم باللعبة ولا تنفذ أي إجراء على الجهاز.'
 try:
  result=client.responses.create(
   model=MODEL,
   instructions=gaming_instructions,
   input=[{'role':'user','content':[
    {'type':'input_text','text':body.question},
    {'type':'input_image','image_url':data_url}
   ]}]
  )
  answer=(result.output_text or '').strip() or 'لم أتمكن من تحليل اللقطة.'
  return {'analysis':answer,'mode':'screenshot_coach'}
 except Exception as exc:
  raise HTTPException(502,'Gaming analysis failed: '+type(exc).__name__)
