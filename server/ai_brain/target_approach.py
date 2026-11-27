"""Image-based target alignment and short, stop-and-observe drive pulses."""
import math

from server.ai_brain.navigation import Navigation

STOP_DISTANCE_CM = 30
NEAR_TARGET_CM = 40
NEAR_TARGET_RELEASE_CM = 50
CENTER_TOLERANCE = .05
CONFIRM_FRAMES = 3
TURN_SECONDS = .10
ALIGN_COARSE_SECONDS = .20
ALIGN_MEDIUM_SECONDS = .13
ALIGN_FINE_SECONDS = .09
FORWARD_SECONDS = .15
NEAR_FORWARD_SECONDS = .10
FRESH_SECONDS = .75
GRAB_DELAY_SECONDS = 1.0
AVOID_FORWARD_SECONDS = .15


def overlap(first, second):
    x, y, w, h = first
    sx, sy, sw, sh = second
    intersection = max(0, min(x + w, sx + sw) - max(x, sx)) * max(0, min(y + h, sy + sh) - max(y, sy))
    return intersection, w * h + sw * sh - intersection


class TargetApproach:
    def __init__(self):
        self.avoidance = Navigation()
        self.reset()

    def reset(self):
        self.sequence = -1
        self.target = None
        self.near_target = False
        self.count = 0
        self.command = 'stop'
        self.until = None
        self.stopped_at = None
        self.phase = 'waiting'
        self.reason = 'รอยืนยันเป้าหมาย 3 เฟรมใหม่'
        self.observed_at = None
        self.centered_since = None
        self.avoiding = False
        self.avoid_stage = 'turn'
        self.avoid_direction = None
        self.avoid_advance_ok = False
        self.avoid_return_pending = False
        self.avoidance.reset()

    def observe(self, result, now):
        """Watch while navigating; only three new frames of one target take over."""
        age, captured = result.get('age_seconds'), result.get('received_at')
        if (result.get('state') != 'ready'
                or type(age) not in (int, float) or not math.isfinite(age) or not 0 <= age < FRESH_SECONDS
                or type(captured) not in (int, float) or not math.isfinite(captured)
                or not 0 <= now - captured < FRESH_SECONDS):
            self.target, self.count = None, 0
            return False
        sequence = result.get('sequence', -1)
        if sequence <= self.sequence:
            return False
        self.sequence = sequence
        if ((self.stopped_at is not None and captured <= self.stopped_at)
                or (self.observed_at is not None and captured <= self.observed_at)):
            return False
        size = result.get('frame_size')
        if (not size or len(size) != 2
                or not all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in size)):
            self.target, self.count = None, 0
            return False
        if self.observed_at is not None and captured - self.observed_at >= FRESH_SECONDS:
            self.target, self.count = None, 0
        self.observed_at = captured
        target = self._select(result)
        if target is None:
            self.target, self.count = None, 0
            target = self._select(result)
        self.target = target
        self.count = self.count + 1 if target is not None else 0
        return self.count >= CONFIRM_FRAMES

    def acknowledge_stop(self, now):
        if self.stopped_at is None:
            self.stopped_at = now
        if self.avoiding:
            self.avoidance.acknowledge_stop(now)

    def _stop(self, phase, reason):
        if phase not in ('settling', 'arrived'):
            self.centered_since = None
        self.command = 'stop'
        self.until = None
        self.phase, self.reason = phase, reason
        return 'stop'

    def _select(self, result):
        width, height = result['frame_size']
        candidates = []
        for obj in result.get('objects', []):
            box = obj.get('box', [])
            if (not obj.get('target_id') or len(box) != 4
                    or not all(type(v) in (int, float) and math.isfinite(v) for v in box)):
                continue
            x, y, w, h = box
            if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > width or y + h > height:
                continue
            normalized = [x / width, y / height, w / width, h / height]
            candidate = dict(obj, normalized_box=normalized)
            if self.target is not None:
                if obj['target_id'] != self.target['target_id']:
                    continue
                intersection, union = overlap(normalized, self.target['normalized_box'])
                if intersection / max(union, 1e-9) < .2:
                    continue
            candidates.append(candidate)
        if not candidates:
            return None
        if self.target is None:
            return min(candidates, key=lambda obj: abs(obj['normalized_box'][0] + obj['normalized_box'][2] / 2 - .5))
        return max(candidates, key=lambda obj: overlap(obj['normalized_box'], self.target['normalized_box'])[0])

    def _path_clear(self, result, command='forward'):
        """Only exempt depth components mostly inside the selected target box."""
        if self.near_target:
            return True
        overlay = result.get('depth_overlay') or {}
        sides = overlay.get('sides', {})
        if any(type(sides.get(side)) is not bool for side in ('left', 'right')):
            return False
        width, height = result['frame_size']
        zone = overlay.get('zone', [0, .5, 1, .95])
        x1, y1, x2, y2 = zone
        watched_sides = ('left', 'right')
        if command == 'left':
            x2 = (x1 + x2) / 2
            watched_sides = ('left',)
        elif command == 'right':
            x1 = (x1 + x2) / 2
            watched_sides = ('right',)
        watch = [x1 * width, y1 * height, (x2 - x1) * width, (y2 - y1) * height]
        boxes = overlay.get('boxes', [])
        if not boxes:
            return not any(sides[side] for side in watched_sides)
        for box in boxes:
            if overlap(box, watch)[0] <= 0:
                continue
            intersection, _ = overlap(box, self.target['box'])
            if intersection / max(1, box[2] * box[3]) < .6:
                return False
        return True

    def _obstacle_sides(self, result):
        if self.near_target:
            return {'left': False, 'right': False}
        sides = (result.get('depth_overlay') or {}).get('sides', {})
        if any(type(sides.get(side)) is not bool for side in ('left', 'right')):
            return {'left': None, 'right': None}
        return {side: not self._path_clear(result, side) for side in ('left', 'right')}

    def _update_near_target(self):
        distance = self.target.get('distance_cm')
        limit = NEAR_TARGET_RELEASE_CM if self.near_target else NEAR_TARGET_CM
        self.near_target = (type(distance) in (int, float) and math.isfinite(distance)
                            and 0 < distance <= limit)

    def _begin_avoidance(self):
        if self.avoid_return_pending:
            return self._stop('replan', 'กลับหาเป้าหมายแล้วติดสิ่งกีดขวางซ้ำ · ค้นหาทางใหม่')
        self.avoiding = True
        self.avoid_stage = 'turn'
        self.avoid_direction = None
        self.avoid_advance_ok = False
        self.avoidance.reset()
        self.stopped_at = None
        return self._stop('avoid_wait', 'หยุดก่อนหลบสิ่งกีดขวาง · พักการจัดกลางเป้าหมาย')

    def _avoid(self, result, new, now, captured):
        sides = self._obstacle_sides(result)
        clear = all(value is False for value in sides.values())
        if self.avoid_stage == 'advance':
            if self.until is None:
                self.avoid_stage = 'check'
                self.avoid_advance_ok = False
                self.stopped_at = None
                return self._stop('avoid_check', 'หยุดตรวจทางใหม่ก่อนขยับหลบต่อ')
            distance = self.target.get('distance_cm')
            unsafe = new and (not clear or type(distance) not in (int, float)
                              or not math.isfinite(distance) or distance <= STOP_DISTANCE_CM)
            if now < self.until and not unsafe:
                return 'forward'
            self.avoid_advance_ok = not unsafe
            self.avoid_stage = 'check'
            self.stopped_at = None
            return self._stop('avoid_check', 'หยุดตรวจทางหลังขยับพ้นสิ่งกีดขวาง · รอภาพใหม่')
        if self.avoid_stage == 'check':
            if not new or self.stopped_at is None or captured <= self.stopped_at:
                return 'stop'
            if any(value is None for value in sides.values()):
                return self._stop('avoid_check', 'หยุดตรวจทางหลังหลบ · ยังประเมินทางไม่ได้')
            if clear and self.avoid_advance_ok:
                self.avoiding = False
                self.avoidance.reset()
                self.avoid_return_pending = True
                self.stopped_at = None
                return self._stop('observing', 'ขยับพ้นและทางยังโล่ง · เตรียมกลับไปจัดกลางเป้าหมาย')
            self.avoid_stage = 'turn'
            self.avoidance.reset()
            return self._stop('avoid_wait', 'ทางยังไม่พร้อมหลังขยับ · หลบต่อก่อนจัดกลาง')
        if self.until is not None:
            unsafe = new and (sides.get(self.command) is not False or
                              clear)
            if now < self.until and not unsafe:
                return self.command
            self.stopped_at = None
            return self._stop('avoid_wait', 'หยุดดูทางหลังหลบ · รอภาพใหม่หลังหยุด')
        searching = self.avoidance.search_phase is not None
        if not searching and (not new or self.stopped_at is None or captured <= self.stopped_at):
            return 'stop'
        overlay = result.get('depth_overlay') or {}
        scores = overlay.get('obstacle_scores') or {'left': .5, 'right': .5}
        command = self.avoidance.decide(sides, result['sequence'], scores=scores, now=now,
                                        received_at=captured, fresh_seconds=FRESH_SECONDS)
        if command == 'forward':
            # Translate before re-aligning; turning back immediately recreates the obstruction.
            distance = self.target.get('distance_cm')
            if (type(distance) not in (int, float) or not math.isfinite(distance)
                    or distance <= STOP_DISTANCE_CM):
                return self._stop('replan', 'ระยะไม่พอหรือไม่พร้อมขยับหลบ · ค้นหาทางใหม่')
            self.avoidance.reset()
            self.avoid_stage = 'advance'
            self.avoid_advance_ok = False
            self.command = 'forward'
            self.until = now + AVOID_FORWARD_SECONDS
            self.stopped_at = None
            self.phase, self.reason = 'avoid_advance', 'ทางโล่งครบ 3 เฟรม · ขยับหน้าสั้น ๆ ก่อนกลับหาเป้าหมาย'
            return 'forward'
        if command == 'stop':
            return self._stop('avoid_wait', self.avoidance.search_reason or
                              'กำลังหลบ · รอยืนยันทิศทางหรือทางโล่ง 3 เฟรมใหม่')
        if self.avoid_direction is not None and command != self.avoid_direction:
            # A newly confirmed open side starts a new round, after a stop acknowledgement.
            self.avoid_direction = command
            self.avoidance.reset()
            self.avoidance.sequence = result['sequence']
            self.avoidance.candidate = command
            self.avoidance.count = CONFIRM_FRAMES
            self.stopped_at = None
            return self._stop('avoid_wait', 'ยืนยันด้านที่โล่งครบ 3 เฟรม · จบรอบเดิมก่อนเปลี่ยนทิศหลบ')
        self.avoid_direction = command
        self.command = command
        self.stopped_at = None
        if self.avoidance.search_phase is None:
            self.until = now + TURN_SECONDS
        self.phase = 'avoiding'
        self.reason = self.avoidance.search_reason or (
            'หลบไปทางซ้าย · พักการจัดกลางเป้าหมาย' if command == 'left' else
            'หลบไปทางขวา · พักการจัดกลางเป้าหมาย')
        return command

    def decide(self, result, now):
        if self.phase == 'grab_sent':
            return 'stop'
        age = result.get('age_seconds')
        captured = result.get('received_at')
        if (result.get('state') != 'ready' or type(age) not in (int, float)
                or not math.isfinite(age) or not 0 <= age < FRESH_SECONDS
                or type(captured) not in (int, float) or not math.isfinite(captured)
                or not 0 <= now - captured < FRESH_SECONDS):
            self.count = 0
            self.near_target = False
            return self._stop('waiting', 'ภาพเป้าหมายไม่สด · หยุดรอผลใหม่')
        sequence = result.get('sequence', -1)
        new = sequence > self.sequence
        if new:
            self.sequence = sequence
            size = result.get('frame_size')
            if (not size or len(size) != 2
                    or not all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in size)):
                self.count = 0
                self.near_target = False
                return self._stop('waiting', 'ขนาดภาพไม่พร้อม')
            target = self._select(result)
            if target is None:
                self.count = 0
                self.near_target = False
                return self._stop('lost', 'ไม่พบเป้าหมายเดิม')
            self.target = target
            self._update_near_target()
            if self.near_target:
                self.avoid_return_pending = False
                if self.avoiding:
                    self.avoiding = False
                    self.avoidance.reset()
                    self.avoid_stage = 'turn'
                    self.avoid_direction = None
                    self.avoid_advance_ok = False
                    self.stopped_at = None
                    return self._stop('observing', 'เข้าโซนใกล้เป้าหมาย · พักการหลบและหยุดก่อนจัดกลาง')
            if (not self.avoiding and self.count >= CONFIRM_FRAMES
                    and any(value is True for value in self._obstacle_sides(result).values())):
                return self._begin_avoidance()
            if self.until is not None and not self.avoiding:
                distance = target.get('distance_cm')
                error = target['normalized_box'][0] + target['normalized_box'][2] / 2 - .5
                if (type(distance) not in (int, float) or not math.isfinite(distance) or distance <= 0
                        or not self._path_clear(result, self.command)
                        or (self.command == 'forward' and
                            (distance <= STOP_DISTANCE_CM or abs(error) > CENTER_TOLERANCE))
                        or (self.command == 'left' and error >= -CENTER_TOLERANCE)
                        or (self.command == 'right' and error <= CENTER_TOLERANCE)):
                    return self._stop('observing', 'หยุดประเมินตำแหน่งและระยะเป้าหมายใหม่')
        if self.avoiding:
            return self._avoid(result, new, now, captured)
        # A pulse expires even if inference has not produced another frame.
        if self.until is not None:
            if now < self.until:
                return self.command
            if self.command == 'forward':
                self.avoid_return_pending = False
            return self._stop('observing', 'หยุดรอภาพใหม่หลังขยับ')
        if not new or self.stopped_at is None or captured <= self.stopped_at:
            return 'stop'
        self.count = min(CONFIRM_FRAMES, self.count + 1)
        if self.count < CONFIRM_FRAMES:
            return self._stop('confirming', f'ยืนยันเป้าหมาย {self.count}/{CONFIRM_FRAMES} เฟรม')
        if any(value is True for value in self._obstacle_sides(result).values()):
            return self._begin_avoidance()
        distance = self.target.get('distance_cm')
        if (type(distance) not in (int, float) or not math.isfinite(distance) or distance <= 0):
            return self._stop('waiting', 'ยังประเมินระยะเป้าหมายไม่ได้ · หยุดรอ')
        x, _, w, _ = self.target['normalized_box']
        error = x + w / 2 - .5
        # Inside the stop distance, align in place before waiting to grab.
        # Forward motion is only possible below when the target is farther away.
        if distance <= STOP_DISTANCE_CM and abs(error) <= CENTER_TOLERANCE:
            if not self._path_clear(result):
                return self._stop('blocked', 'มีสิ่งกีดขวางอื่นหรือยังประเมินทางไม่ได้ · หยุดรอ')
            if self.centered_since is None:
                self.centered_since = now
            if now - self.centered_since >= GRAB_DELAY_SECONDS:
                return self._stop('arrived', 'เป้าหมายอยู่กลางครบเวลา · พร้อมหยิบ')
            return self._stop('settling', 'ถึงระยะและอยู่กลาง · หยุดรอ 1 วินาทีก่อนหยิบ')
        desired = ('left' if error < 0 else 'right') if abs(error) > CENTER_TOLERANCE else 'forward'
        if not self._path_clear(result, desired):
            return self._stop('blocked', 'มีสิ่งกีดขวางอื่นหรือยังประเมินทางไม่ได้ · หยุดรอ')
        self.centered_since = None
        if abs(error) > CENTER_TOLERANCE:
            self.command = desired
            duration = (ALIGN_COARSE_SECONDS if abs(error) >= .20 else
                        ALIGN_MEDIUM_SECONDS if abs(error) >= .10 else ALIGN_FINE_SECONDS)
            self.phase, self.reason = 'aligning', 'กำลังจัดเป้าหมายให้อยู่กลางภาพ'
        else:
            self.command = 'forward'
            duration = NEAR_FORWARD_SECONDS if distance < STOP_DISTANCE_CM * 2 else FORWARD_SECONDS
            self.phase, self.reason = 'approaching', f'กำลังเข้าหาเป้าหมาย · ระยะประมาณ {distance:g} ซม.'
        self.until = now + duration
        self.stopped_at = None
        return self.command
