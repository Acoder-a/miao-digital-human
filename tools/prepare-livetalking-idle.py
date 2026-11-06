"""Select real closed-mouth and blink frames without modifying user media.

Run in an isolated environment with MediaPipe and OpenCV installed. The output
is an index sidecar alongside a previously prepared LiveTalking avatar.
"""
from pathlib import Path
import argparse
import json
import math

import cv2
import mediapipe as mp
import numpy as np


def distance(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('avatar_dir', type=Path)
    args = parser.parse_args()
    directory = args.avatar_dir.resolve()
    paths = sorted((directory / 'full_imgs').glob('*.png'), key=lambda p: int(p.stem))
    if not paths:
        raise SystemExit('No prepared frames found')
    observations = []
    with mp.solutions.face_mesh.FaceMesh(
        static_image_mode=False, max_num_faces=1, refine_landmarks=False,
        min_detection_confidence=0.6, min_tracking_confidence=0.6,
    ) as mesh:
        for index, path in enumerate(paths):
            image = cv2.imread(str(path))
            if image is None:
                continue
            h, w = image.shape[:2]
            if max(h, w) > 640:
                image = cv2.resize(image, (round(w * 640 / max(h, w)), round(h * 640 / max(h, w))))
            result = mesh.process(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
            if not result.multi_face_landmarks:
                continue
            points = result.multi_face_landmarks[0].landmark
            width = max(distance(points[33], points[263]), 1e-6)
            mouth = distance(points[13], points[14]) / width
            eyes = (distance(points[159], points[145]) + distance(points[386], points[374])) / (2 * width)
            observations.append((index, mouth, eyes, points[1].x, points[1].y))
    if len(observations) < 10:
        raise SystemExit('Not enough identifiable face frames')
    by_index = {row[0]: row for row in observations}
    mouth_limit = min(0.055, max(0.012, float(np.quantile([row[1] for row in observations], 0.25)) + 0.008))
    closed = [row for row in observations if row[1] <= mouth_limit]
    if not closed:
        raise SystemExit('No reliable closed-mouth frame detected')
    eye_open = float(np.quantile([row[2] for row in closed], 0.8))
    blink_candidates = sorted((row for row in observations if row[2] < eye_open * 0.65), key=lambda row: row[2])
    sequence = None
    base_index = None
    for blink in blink_candidates:
        centre = blink[0]
        for radius in range(8, 2, -1):
            # Use the real closing half and play it backwards to reopen. This
            # also works when the source starts speaking immediately after a blink.
            segment = [by_index.get(i) for i in range(centre - radius, centre + 1)]
            if any(row is None for row in segment):
                continue
            anchor = segment[0]
            if anchor[2] < eye_open * 0.75:
                continue
            if any(math.hypot(row[3] - anchor[3], row[4] - anchor[4]) > 0.025 for row in segment):
                continue
            matching = [row for row in closed if row[2] >= eye_open * 0.75 and
                        math.hypot(row[3] - anchor[3], row[4] - anchor[4]) <= 0.02]
            if not matching:
                continue
            base_index = min(matching, key=lambda row: abs(row[0] - anchor[0]))[0]
            sequence = [row[0] for row in segment]
            break
        if sequence:
            break
    if sequence:
        # Hold the first real frame, play a natural blink and reverse to the
        # same frame. No mouth textures or synthetic animation are added.
        indices = [sequence[0]] * 75 + sequence + list(reversed(sequence[:-1]))
    else:
        open_eyes = [row for row in closed if row[2] >= eye_open * 0.8]
        best = min(open_eyes or closed, key=lambda row: row[1])
        indices = [best[0]]
    result = {'version': 2, 'frame_count': len(paths), 'blink_found': bool(sequence),
              'base_index': base_index if sequence else indices[0], 'indices': indices}
    target = directory / 'idle_frames.json'
    temporary = target.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(result), encoding='utf-8')
    temporary.replace(target)
    print(json.dumps({'frames': len(paths), 'detected': len(observations),
                      'closed_frames': len(closed), 'blink_candidates': len(blink_candidates),
                      'eye_open': eye_open, 'min_eye': min(row[2] for row in closed),
                      'min_eye_all': min(row[2] for row in observations),
                      'mouth_limit': mouth_limit,
                      'blink_neighbours': [[r[0] - c[0], round(r[1], 4), round(r[2], 4)]
                                           for c in blink_candidates[:1]
                                           for r in observations if abs(r[0] - c[0]) <= 8],
                      'blink_found': bool(sequence), 'idle_length': len(indices)}))


if __name__ == '__main__':
    main()
