import os, sys, traceback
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
wav=a._normalize_to_wav(p)
print('WAV', wav, wav.stat().st_size if wav and wav.exists() else 'GONE', flush=True)
try:
    r=a._paraformer(wav)
    print('PARAFORMER RETURNED', 'None' if r is None else 'dict', flush=True)
except Exception as e:
    print('PARAFORMER RAISED', repr(e)[:300], flush=True)
    traceback.print_exc()
