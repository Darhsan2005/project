"""Creates database, app user, tables, demo data and .env. --reset drops the database first."""
import os,sys,secrets,getpass,pathlib,pymysql
from werkzeug.security import generate_password_hash as h
R=pathlib.Path(__file__).parent.parent
env=R/'.env'
old=dict(l.split('=',1) for l in env.read_text().split()) if env.exists() else {}
db=os.getenv('MYSQL_DATABASE','mams'); user=db+'_app'
pw=old.get('MYSQL_PASSWORD') or secrets.token_urlsafe(18)
host,port=os.getenv('MYSQL_HOST','127.0.0.1'),int(os.getenv('MYSQL_PORT',3306))
root=os.getenv('MYSQL_ROOT_PASSWORD')
if root is None: root=getpass.getpass('MySQL root password: ')
c=pymysql.connect(host=host,port=port,user=os.getenv('MYSQL_ROOT_USER','root'),password=root,autocommit=True)
q=c.cursor()
if '--reset' in sys.argv: q.execute(f'DROP DATABASE IF EXISTS `{db}`')
q.execute(f'CREATE DATABASE IF NOT EXISTS `{db}`')
for at in ('localhost','127.0.0.1'):
    q.execute(f"CREATE USER IF NOT EXISTS '{user}'@'{at}' IDENTIFIED BY %s",(pw,))
    q.execute(f"ALTER USER '{user}'@'{at}' IDENTIFIED BY %s",(pw,))
    q.execute(f"GRANT SELECT,INSERT,UPDATE ON `{db}`.* TO '{user}'@'{at}'")
q.execute(f'USE `{db}`')
q.execute('SHOW TABLES')
if not q.fetchall():
    for s in (R/'database/schema.sql').read_text().split(';\n'):
        if s.strip(): q.execute(s)
    for t,v in [('roles',['ADMIN','COMMANDER','LOGISTICS']),('bases',['Base Alpha','Base Bravo','Base Charlie']),('equipment',['Utility Vehicle','Field Radio','Medical Kit'])]:
        q.executemany(f'INSERT INTO {t}(name) VALUES(%s)',v)
    for u,r,b in [('admin',1,None),('commander',2,1),('logistics',3,1)]:
        q.execute('INSERT INTO users(username,password_hash,role_id,base_id) VALUES(%s,%s,%s,%s)',(u,h('Demo@12345'),r,b))
    for b in (1,2,3):
        for e,n in ((1,20),(2,80),(3,150)):
            q.execute("INSERT INTO purchases(base_id,equipment_id,quantity,date,reference,created_by) VALUES(%s,%s,%s,'2026-11-01',%s,1)",(b,e,n,f'SEED-{b}-{e}'))
env.write_text(f"MYSQL_HOST={host}\nMYSQL_PORT={port}\nMYSQL_DATABASE={db}\nMYSQL_USER={user}\nMYSQL_PASSWORD={pw}\nJWT_SECRET={old.get('JWT_SECRET') or secrets.token_hex(32)}\n")
env.chmod(0o600)
print('Database ready:',db)
