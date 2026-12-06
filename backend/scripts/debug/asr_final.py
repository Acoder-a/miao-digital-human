import os, sys, time, asyncio, traceback
from pathlib import Path
env_val=None
for line in open('.env', encoding='utf-8'):
    line=line.strip()
    if line.startswith('DASHSCOPE_API_KEY='):
        env_val=line.split('=',1)[1].strip()
os.environ['DASHSCOPE_API_KEY']=env_val
sys.path.insert(0,'.')
from miaoban.models import AudioInputAdapter
a=AudioInputAdapter()
p=Path('_test_audio/258350e4-6275-4b4d-9aca-bcb0213c59be.m4a')
t0=time.time()
try:
    r=asyncio.new_event_loop().run_until_complete(a.transcribe(p))
    print('ELAPSED', round(time.time()-t0,1),'s', flush=True)
    print('ENGINE', r.get('engine'), flush=True)
    print('CHARS', len(r.get('transcript','')), flush=True)
    print('SEGMENTS', len(r.get('segments',[])), flush=True)
    print('--- HEAD 400 ---', flush=True)
    print(r.get('transcript','')[:400], flush=True)
except Exception as e:
    print('FAIL', repr(e)[:200], flush=True)
    traceback.print_exc()
