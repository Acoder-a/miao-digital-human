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
print('WAV', wav.stat().st_size, flush=True)
from dashscope.audio.asr import Recognition, RecognitionCallback
for model, sr in [('sensevoice-v1',16000),('paraformer-8k-v2',8000),('paraformer-v1',16000)]:
    print('===', model, '===', flush=True)
    try:
        rec=Recognition(model=model, callback=RecognitionCallback(), format='wav', sample_rate=sr)
        res=rec.call(file=str(wav))
        print('  status', getattr(res,'status_code',None), 'code', getattr(res,'code',None), 'msg', str(getattr(res,'message',None))[:80], flush=True)
        s=res.get_sentence()
        print('  sentences', len(s) if s else 0, flush=True)
        if s: print('  head', str(s[0])[:120], flush=True)
    except Exception as e:
        print('  EXC', repr(e)[:160], flush=True)
