"""Enable Wav2Lip silence inference while retaining the source video's motion."""
from pathlib import Path
import sys

path = Path(sys.argv[1]) / 'avatars' / 'base_avatar.py'
source = path.read_text(encoding='utf-8')
original_source = source
old = '''            if is_all_silence: #全为静音数据，只需要取fullimg，不需要推理
                for i in range(self.batch_size):
                    idx = mirror_index(length, index)
                    self.res_frame_queue.put((None, audio_frames[i*2:i*2+2], idx))
                    index = index + 1
'''
new = '''            if is_all_silence: # Wav2Lip generates a closed mouth on each natural-motion frame.
                silent_pred = (self.inference_batch(index, np.zeros_like(audiofeat_batch))
                               if self.__class__.__name__ == 'LipReal' else None)
                for i in range(self.batch_size):
                    idx = mirror_index(length, index)
                    frame = silent_pred[i] if silent_pred is not None else None
                    self.res_frame_queue.put((frame, audio_frames[i*2:i*2+2], idx))
                    index = index + 1
'''
old_target = '''                else:
                    target_frame = self.frame_list_cycle[idx]
                
                if enable_transition:
'''
new_target = '''                else:
                    target_frame = (self.paste_back_frame(res_frame, idx)
                                    if res_frame is not None else self.frame_list_cycle[idx].copy())
                
                if enable_transition:
'''
if old in source and old_target in source:
    source = source.replace(old, new, 1).replace(old_target, new_target, 1)
if ('if is_all_silence: # Wav2Lip generates a closed mouth' not in source or
        (new_target not in source and 'def _stable_blink_frame(self, index):' not in source)):
    raise SystemExit('LiveTalking source differs; idle patch was not applied')

init = '        last_speaking = False\n'
smooth_init = '        last_speaking = False\n        idle_mouth_previous = None\n'
frame_line = '                    frame = silent_pred[i] if silent_pred is not None else None\n'
smooth_frame = '''                    frame = silent_pred[i].copy() if silent_pred is not None else None
                    if frame is not None:
                        h, w = frame.shape[:2]
                        y, x1, x2 = int(h * 0.58), int(w * 0.2), int(w * 0.8)
                        mouth = frame[y:, x1:x2]
                        if idle_mouth_previous is not None:
                            mouth[:] = cv2.addWeighted(mouth, 0.08, idle_mouth_previous, 0.92, 0)
                        idle_mouth_previous = mouth.copy()
'''
reset_anchor = '''            else:
                if current_speaking and not last_speaking and self.custom_index.get(1) is not None:'''
reset_new = '''            else:
                idle_mouth_previous = None
                if current_speaking and not last_speaking and self.custom_index.get(1) is not None:'''
previous_smoothing = smooth_frame.replace('mouth, 0.08, idle_mouth_previous, 0.92', 'mouth, 0.4, idle_mouth_previous, 0.6')
if previous_smoothing in source:
    source = source.replace(previous_smoothing, smooth_frame, 1)
if smooth_frame not in source:
    if init not in source or frame_line not in source or reset_anchor not in source:
        raise SystemExit('LiveTalking source differs; idle smoothing was not applied')
    source = source.replace(init, smooth_init, 1).replace(frame_line, smooth_frame, 1).replace(reset_anchor, reset_new, 1)
idle_setup = '''        idle_mouth_previous = None
        idle_indices = []
        idle_position = 0
        if self.__class__.__name__ == 'LipReal':
            try:
                idle_path = os.path.join('data', 'avatars', self.opt.avatar_id, 'idle_frames.json')
                with open(idle_path, encoding='utf-8') as f:
                    idle_data = json.load(f)
                candidate = idle_data.get('indices', [])
                if (idle_data.get('blink_found') and idle_data.get('frame_count') == length
                        and candidate and all(isinstance(i, int) and 0 <= i < length for i in candidate)):
                    idle_indices = candidate
                    logger.info('Using %d verified source frames for idle blinking', len(idle_indices))
            except (OSError, ValueError, TypeError):
                pass
'''
if '        idle_indices = []\n' not in source:
    if smooth_init not in source:
        raise SystemExit('Cannot install idle frame selection')
    source = source.replace(smooth_init, '        last_speaking = False\n' + idle_setup, 1)
    source = source.replace("if self.__class__.__name__ == 'LipReal' else None)",
                            "if self.__class__.__name__ == 'LipReal' and not idle_indices else None)", 1)
    anchor = '                    idx = mirror_index(length, index)\n                    frame = silent_pred[i].copy()'
    replacement = '''                    if idle_indices:
                        idx = idle_indices[idle_position % len(idle_indices)]
                        idle_position += 1
                    else:
                        idx = mirror_index(length, index)
                    frame = silent_pred[i].copy()'''
    if anchor not in source:
        raise SystemExit('Cannot install idle frame index')
    source = source.replace(anchor, replacement, 1)
method_marker = '    def _stable_blink_frame(self, index):\n'
if method_marker not in source:
    anchor = '    def get_avatar_length(self):\n'
    method = '''    def _stable_blink_frame(self, index):
        # Keep the user's real closed-mouth frame unchanged, and reveal only
        # the real eye motion from the selected source frames with soft edges.
        base_index = self._idle_base_index
        cache = getattr(self, '_idle_blink_cache', None)
        if cache is None:
            cache = self._idle_blink_cache = {}
        if index not in cache:
            base = self.frame_list_cycle[base_index].copy()
            current = self.frame_list_cycle[index]
            y1, y2, x1, x2 = map(int, self.coord_list_cycle[base_index])
            h, w = y2 - y1, x2 - x1
            top, bottom = max(0, y1 + int(h * .08)), min(base.shape[0], y1 + int(h * .52))
            left, right = max(0, x1 + int(w * .04)), min(base.shape[1], x2 - int(w * .04))
            if bottom > top and right > left:
                mask = np.zeros((bottom - top, right - left), dtype=np.float32)
                py, px = max(1, int(mask.shape[0] * .12)), max(1, int(mask.shape[1] * .08))
                mask[py:-py, px:-px] = 1.0
                blur = max(3, (min(mask.shape) // 5) | 1)
                mask = cv2.GaussianBlur(mask, (blur, blur), 0)[..., None]
                original = base[top:bottom, left:right].astype(np.float32)
                eyes = current[top:bottom, left:right].astype(np.float32)
                base[top:bottom, left:right] = np.clip(original * (1 - mask) + eyes * mask, 0, 255).astype(np.uint8)
            cache[index] = base
        return cache[index].copy()

'''
    if anchor not in source:
        raise SystemExit('Cannot install stable blink compositor')
    source = source.replace(anchor, method + anchor, 1)
    source = source.replace('                    idle_indices = candidate\n',
                            "                    idle_indices = candidate\n                    base_idx = idle_data.get('base_index', candidate[0])\n                    self._idle_base_index = base_idx if isinstance(base_idx, int) and 0 <= base_idx < length else candidate[0]\n", 1)
    old_frame = '''                    target_frame = (self.paste_back_frame(res_frame, idx)
                                    if res_frame is not None else self.frame_list_cycle[idx].copy())'''
    new_frame = '''                    target_frame = (self.paste_back_frame(res_frame, idx)
                                    if res_frame is not None else
                                    self._stable_blink_frame(idx) if hasattr(self, '_idle_base_index')
                                    else self.frame_list_cycle[idx].copy())'''
    if old_frame not in source:
        raise SystemExit('Cannot install stable idle frame selection')
    source = source.replace(old_frame, new_frame, 1)
legacy_base = '                    self._idle_base_index = candidate[0]\n'
new_base = "                    base_idx = idle_data.get('base_index', candidate[0])\n                    self._idle_base_index = base_idx if isinstance(base_idx, int) and 0 <= base_idx < length else candidate[0]\n"
if legacy_base in source:
    source = source.replace(legacy_base, new_base, 1)
old_guard = "if (idle_data.get('blink_found') and idle_data.get('frame_count') == length"
new_guard = "if (idle_data.get('frame_count') == length"
if old_guard in source:
    source = source.replace(old_guard, new_guard, 1)
    source = source.replace("logger.info('Using %d verified source frames for idle blinking', len(idle_indices))",
                            "logger.info('Using %d verified idle frames; natural blink=%s', len(idle_indices), bool(idle_data.get('blink_found')))", 1)
if source != original_source:
    path.write_text(source, encoding='utf-8')
    print('Idle silence and smoothing patch applied')
else:
    print('Idle silence and smoothing patch already applied')
