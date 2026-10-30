import os, sys, traceback
from pathlib import Path
env_val=None
for line in open('.env', encoding='utf-8'):
    line=line.strip()
    if line.startswith('DASHSCOPE_API_KEY='):
        env_val=line.split('=',1)[1].strip()
os.environ['DASHSCOPE_API_KEY']=env_val
print('KEY', env_val[:14], flush=True)
sys.path.insert(0,'.')
from miaoban.models import AudioInputAdapter
a=AudioInputAdapter()
p=Path('_test_audio/258350e4-6275-4b4d-9aca-bcb0213c59be.m4a')
wav=a._normalize_to_wav(p)
print('WAV bytes', wav.stat().st_size, flush=True)
from dashscope.audio.asr import Recognition, RecognitionCallback
rec=Recognition(model='paraformer-v2', callback=RecognitionCallback(), format='wav', sample_rate=16000)
try:
    res=rec.call(file=str(wav))
    print('status_code', getattr(res,'status_code',None), flush=True)
    print('code', getattr(res,'code',None), flush=True)
    print('message', str(getattr(res,'message',None))[:160], flush=True)
    print('output', str(getattr(res,'output',None))[:300], flush=True)
    s=res.get_sentence()
    print('sentences', len(s) if s else 0, flush=True)
except Exception as e:
    print('EXC', repr(e)[:260], flush=True)
    traceback.print_exc()
