"""Unblock WebRTC producer threads when a call is closed."""
from pathlib import Path
import sys

root = Path(sys.argv[1])
path = root / 'server' / 'webrtc.py'
source = path.read_text(encoding='utf-8')
old = '''        self.__video._queue.put((new_frame, None, time.perf_counter()))'''
new = '''        self._put_until_stopped(self.__video._queue, (new_frame, None, time.perf_counter()))'''
old_audio = '''        self.__audio._queue.put((new_frame, eventpoint))'''
new_audio = '''        self._put_until_stopped(self.__audio._queue, (new_frame, eventpoint))'''
marker = '''    def push_video(self, frame):'''
helper = '''    def _put_until_stopped(self, target, item):
        while self.__thread_quit is not None and not self.__thread_quit.is_set():
            try:
                target.put(item, timeout=0.1)
                return
            except queue.Full:
                continue

'''
if helper in source:
    print('WebRTC shutdown patch already applied')
elif old in source and old_audio in source and marker in source:
    source = source.replace(marker, helper + marker, 1).replace(old, new, 1).replace(old_audio, new_audio, 1)
    path.write_text(source, encoding='utf-8')
    print('WebRTC shutdown patch applied')
else:
    raise SystemExit('LiveTalking source differs; shutdown patch was not applied')
