"""Conservative speech-gated lower-face motion tracking; uncertain shots retain their layout."""
import copy


class SpeakerSelector:
    def __init__(self, hold_frames=45, confirm_samples=2):
        self.hold = hold_frames
        self.confirm = confirm_samples
        self.active = self.pending = None
        self.pending_count = 0
        self.last_switch = -hold_frames

    def update(self, frame, activity):
        ranked = sorted(activity, key=activity.get, reverse=True)
        winner = ranked[0] if ranked and activity[ranked[0]] >= 2 else None
        if winner is None:
            return self.active
        if len(ranked) > 1 and activity[winner] < activity[ranked[1]] * 1.35:
            return self.active
        if winner == self.active:
            self.pending = None; self.pending_count = 0
            return self.active
        if self.pending == winner:
            self.pending_count += 1
        else:
            self.pending = winner; self.pending_count = 1
        if self.pending_count >= self.confirm and frame - self.last_switch >= self.hold:
            self.active = winner
            self.last_switch = frame
        return self.active


def apply_speaker_turns(framing, turns):
    result = copy.deepcopy(framing)
    tracks = {t['id'] for t in framing.get('faceTracks', [])}
    segments = []
    for segment in framing.get('segments', []):
        boundaries = {segment['startFrame'], segment['endFrame']}
        for turn in turns:
            boundaries.update(f for f in (turn['startFrame'], turn['endFrame'])
                              if segment['startFrame'] < f < segment['endFrame'])
        points = sorted(boundaries)
        for index, (start, end) in enumerate(zip(points, points[1:])):
            new = {**segment, 'id': f"{segment['id']}-speaker-{index}", 'startFrame': start, 'endFrame': end}
            turn = next((t for t in turns if t['startFrame'] <= start < t['endFrame'] and t['face_id'] in tracks), None)
            if turn:
                new.update(layout='fill', trackedFaceIds=[turn['face_id']], cameraKeyframes=[], manualCrop=None)
            segments.append(new)
    result['segments'] = segments
    return result


def analyze_speakers(source_path, framing, words, *, hold_seconds=1.5):
    import cv2
    import numpy as np
    fps = float(framing['source']['fps'])
    origin = framing.get('captionsOriginFrame', framing.get('clipInFrame', 0))
    start, end = framing['clipInFrame'], framing['clipOutFrame']
    step = max(1, round(fps / 5))
    selector = SpeakerSelector(round(hold_seconds * fps))
    previous = {}
    smoothed = {}
    decisions = []
    capture = cv2.VideoCapture(str(source_path))
    try:
        for frame in range(start, end, step):
            ms = (frame - origin) / fps * 1000
            if not any(w['startMs'] - 80 <= ms <= w['endMs'] + 80 for w in words):
                continue
            capture.set(cv2.CAP_PROP_POS_FRAMES, frame)
            ok, image = capture.read()
            if not ok:
                continue
            height, width = image.shape[:2]
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            activity = {}
            for track in framing.get('faceTracks', []):
                samples = track.get('samples', [])
                if not samples:
                    continue
                box = min(samples, key=lambda s: abs(s['frame'] - frame))
                if abs(box['frame'] - frame) > fps * 0.5:
                    continue
                x, y = max(0, int(box['x'] * width)), max(0, int(box['y'] * height))
                w, h = int(box['w'] * width), int(box['h'] * height)
                face = gray[y:min(height, y+h), x:min(width, x+w)]
                if min(face.shape[:2], default=0) < 20:
                    continue
                face = cv2.resize(face, (48, 64))
                mouth = face[38:57, 10:38]
                forehead = face[6:24, 10:38]
                before = previous.get(track['id'])
                previous[track['id']] = (mouth, forehead)
                if before is None:
                    continue
                motion = max(0.0, float(np.abs(mouth.astype(float)-before[0]).mean()) -
                             0.8 * float(np.abs(forehead.astype(float)-before[1]).mean()))
                value = 0.55 * smoothed.get(track['id'], motion) + 0.45 * motion
                smoothed[track['id']] = value
                activity[track['id']] = value
            winner = selector.update(frame, activity)
            if winner is not None and winner in activity:
                decisions.append((frame, winner))
    finally:
        capture.release()
    turns = []
    for frame, face_id in decisions:
        if turns and turns[-1]['face_id'] == face_id:
            turns[-1]['endFrame'] = min(end, frame + step)
        else:
            turns.append({'startFrame': frame, 'endFrame': min(end, frame + step), 'face_id': face_id,
                          'method': 'speech_gated_mouth_motion'})
    return turns
