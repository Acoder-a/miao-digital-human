import asyncio
import os, sys, time, traceback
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
r=asyncio.get_event_loop().run_until_complete(a.transcribe(p))
print('ELAPSED', round(time.time()-t0,1),'s', flush=True)
print('ENGINE', r.get('engine'), flush=True)
print('CHARS', len(r.get('transcript','')), flush=True)
print('--- HEAD 300 ---', flush=True)
print(r.get('transcript','')[:300], flush=True)
