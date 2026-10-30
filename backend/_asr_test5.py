import os, sys, traceback, json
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
from dashscope.audio.asr import Recognition, RecognitionCallback
for model in ['paraformer-v2','paraformer-realtime-v2']:
    print('=== MODEL', model, '===', flush=True)
    rec=Recognition(model=model, callback=RecognitionCallback(), format='wav', sample_rate=16000)
    try:
        res=rec.call(file=str(wav))
        print('status', getattr(res,'status_code',None), 'code', getattr(res,'code',None), 'msg', str(getattr(res,'message',None))[:120], flush=True)
        print('output', str(getattr(res,'output',None))[:200], flush=True)
        s=res.get_sentence()
        print('sentences', len(s) if s else 0, flush=True)
    except Exception as e:
        print('EXC', repr(e)[:200], flush=True)
