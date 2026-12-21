#!/bin/bash
# Uruchom w katalogu activity_app_backend. Wyłącznie w kopii roboczej testów.
set -euo pipefail
umask 077
.venv/bin/python -B - <<'PY'
import tempfile,subprocess as sp, os,sys,shutil,secrets,time
from pathlib import Path
w=Path(tempfile.mkdtemp())
print(w,flush=True)
for path in ('app','alembic','tests','scripts'):
 shutil.copytree(path,w/path,ignore=shutil.ignore_patterns('__pycache__','.env'))
for f in ['alembic.ini','compose.yaml','requirements.txt']:
 shutil.copy(f,w/f)
os.chdir(w)
pw=secrets.token_hex(24)
def docker(*args):return sp.check_output(['docker',*args],text=True,env={**os.environ,'POSTGRES_PASSWORD':pw}).strip()
pg=docker('run','--rm','--pull=never','-d','--tmpfs','/var/lib/postgresql/data:rw,size=1024m','-p','127.0.0.1::5432','-e','POSTGRES_PASSWORD','postgres:16')
mail=None
try:
 mail=docker('run','--rm','--pull=never','-d','-p','127.0.0.1::1025','-p','127.0.0.1::8025','axllent/mailpit:latest')
 host,port=docker('port',pg,'5432/tcp').split(':')
 assert host=='127.0.0.1' and int(port)>1024 and int(port)!=5432
 for _ in range(60):
  if sp.run(['docker','exec',pg,'pg_isready','-h','127.0.0.1','-U','postgres'],capture_output=True).returncode==0:break
  time.sleep(.5)
 base=f'postgresql+psycopg://postgres:{pw}@{host}:{port}/'
 env=dict(PATH=os.environ['PATH'],HOME=str(w),PYTHON_DOTENV_DISABLED="1",ACCOUNT_TEST_SMTP_PORT=docker('port',mail,'1025/tcp').split(':')[1],ACCOUNT_TEST_MAILPIT_URL='http://'+docker('port',mail,'8025/tcp'))
 for key,name in [('DATABASE_URL','synthetic'),('ACCOUNT_AUTH_TEST_DATABASE_URL','activity_auth_test_s8'),('PRIVACY_TEST_DATABASE_URL','activity_privacy_test_s8'),('RECOMMENDATION_TEST_DATABASE_URL','activity_rotation_test_s8'),('CATALOG_REVISION_TEST_DATABASE_URL','catalog_revision_test')]:
  docker('exec',pg,'createdb','-U','postgres',name);env[key]=base+name
 # Redirect hard-coded in-memory fixtures to fresh databases in the same disposable instance.
 Path('isolated_pg.py').write_text("""import os,sqlalchemy as sa,uuid
def fresh():
 url=sa.make_url(os.environ['DATABASE_URL'])
 assert url.database=='synthetic' and url.host=='127.0.0.1' and url.port!=5432
 name='s8_'+uuid.uuid4().hex
 e=sa.create_engine(url,isolation_level='AUTOCOMMIT')
 with e.connect() as c:c.exec_driver_sql('CREATE DATABASE '+name)
 e.dispose()
 return url.set(database=name).render_as_string(hide_password=False)
""")
 for f in Path("tests").glob("*.py"):
  s=f.read_text()
  if 'sqlite+pysqlite' not in s:continue
  s=s.replace('os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")','')
  s=s.replace('"sqlite+pysqlite:///:memory:"','__import__("isolated_pg").fresh()')
  s=s.replace('f"sqlite+pysqlite:///{tmp_path / \'alembic-test.db\'}"','__import__("isolated_pg").fresh()')
  s=s.replace('connection.exec_driver_sql("PRAGMA foreign_keys=ON")','pass').replace('connect_args={"check_same_thread": False},','').replace('poolclass=StaticPool,','')
  s=s.replace('match="UNIQUE constraint"', 'match="(?i)unique constraint"').replace('match="FOREIGN KEY constraint"', 'match="(?i)foreign key constraint"')
  if f.name=='test_activity_vocabulary_migration.py':
   start=s.index('CREATE TRIGGER corrupt_emotions')
   end=s.index('"""',start)
   s=s[:start]+"""CREATE FUNCTION corrupt_row() RETURNS trigger LANGUAGE plpgsql AS $body$
              BEGIN NEW.emotions := '["sadness"]'::json; RETURN NEW; END $body$;
              CREATE TRIGGER corrupt_emotions BEFORE UPDATE ON activities FOR EACH ROW EXECUTE FUNCTION corrupt_row();
              """+s[end:]
  f.write_text(s)
 with (w/'results').open('w') as f:
  r=sp.run([sys.executable,'-B','-m','pytest','-q','-rs','-p','no:cacheprovider','--tb=short'],env=env,stdout=f,stderr=f)
 s=(w/'results').read_text().replace(pw,'[redacted]')
 (w/'results').write_text(s)
 print(s[-1100:]);sys.exit(r.returncode)
finally:
 if mail: docker('stop',mail)
 docker('stop',pg)
PY
