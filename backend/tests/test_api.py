import os,sys,subprocess,pathlib,datetime,pymysql,pytest
R=pathlib.Path(__file__).parents[2]
# isolated throwaway database; the real .env is restored afterwards
os.environ['MYSQL_DATABASE']='mams_test'
env=R/'.env'; saved=env.read_text() if env.exists() else None
env.unlink(missing_ok=True)
try:
    subprocess.run([sys.executable,R/'database/setup.py','--reset'],check=True)
    os.environ.update(dict(l.split('=',1) for l in env.read_text().split()))
finally:
    env.unlink(missing_ok=True)
    if saved: env.write_text(saved)
sys.path.insert(0,str(R/'backend'))
from app import app
c=app.test_client(); T=str(datetime.date.today())
def login(u):
    return {'Authorization':'Bearer '+c.post('/api/login',json={'username':u,'password':'Demo@12345'}).json['token']}
def post(u,path,**d): return c.post('/api/'+path,json=d,headers=login(u))
def dash(q=''): return c.get('/api/dashboard?base_id=1&equipment_id=1'+q,headers=login('admin')).json

def test_auth():
    assert c.get('/api/purchases').status_code==401
    assert c.post('/api/login',json={'username':'admin','password':'x'}).status_code==401
    h=login('admin'); assert c.post('/api/logout',headers=h).status_code==200
    assert c.get('/api/bases',headers=h).status_code==401
def test_roles():
    for u,path,code in [('commander','users',403),('logistics','assignments',403),('commander','dashboard?base_id=2',403),('logistics','audit',403),('admin','users',200)]:
        assert c.get('/api/'+path,headers=login(u)).status_code==code,path
    assert post('commander','purchases').status_code==403
    assert post('logistics','purchases',base_id=2,equipment_id=1,quantity=1,date=T,reference='X').status_code==403
def test_flow():
    k=dict(equipment_id=1,date=T)
    assert post('logistics','purchases',base_id=1,quantity=10,reference='P1',**k).status_code==201
    assert post('logistics','purchases',base_id=1,quantity=10,reference='P1',**k).status_code==409
    assert post('logistics','purchases',base_id=1,quantity=-1,reference='P2',**k).status_code==400
    t=dict(from_base_id=1,to_base_id=2,**k)
    assert post('logistics','transfers',quantity=999,reference='T0',**t).status_code==409
    assert post('logistics','transfers',quantity=5,reference='T1',**t).status_code==201
    assert post('logistics','transfers',quantity=1,reference='T9',**{**t,'date':'2026-10-01'}).status_code==409
    a=post('commander','assignments',base_id=1,quantity=8,personnel_id='SYN-1',personnel_name='Demo Person',**k).json['id']
    assert dash()['closing']==25 and dash()['assigned']==8
    assert post('logistics','transfers',quantity=18,reference='T2',**t).status_code==409
    assert post('commander',f'assignments/{a}/return',quantity=2).status_code==200
    assert post('commander','expenditures',assignment_id=a,quantity=3,date=T,reason='drill').status_code==201
    assert post('commander',f'assignments/{a}/return',quantity=4).status_code==409
    d=dash(); assert (d['purchases'],d['transfer_out'],d['net_movement'],d['expended'],d['closing'],d['assigned'])==(30,5,25,3,22,3)
    d=dash('&from='+T); assert (d['opening'],d['net_movement'],d['closing'])==(20,5,22)
def test_audit():
    rows=c.get('/api/audit',headers=login('admin')).json
    assert {'purchases','transfers','assignments','expenditures'}<={r['type'] for r in rows}
    db=pymysql.connect(host=os.environ['MYSQL_HOST'],user=os.getenv('MYSQL_ROOT_USER','root'),password=os.getenv('MYSQL_ROOT_PASSWORD',''))
    with pytest.raises(pymysql.MySQLError): db.cursor().execute('DELETE FROM mams_test.audit_logs')
