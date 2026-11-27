import math

TURN_SECONDS = 0.35
YELLOW_HOLD_SECONDS = 3.0


class Navigation:
    def __init__(self):
        self.reset()

    def reset(self):
        self.command = "stop"
        self.candidate = None
        self.count = 0
        self.sequence = None
        self.search_phase = None
        self.search_direction = None
        self.turn_until = None
        self.stopped_at = None
        self.failure = None
        self.yellow_since = None
        self.yellow_last_frame = None

    @property
    def search_reason(self):
        if self.search_phase == 'turning':
            direction = 'ซ้าย' if self.search_direction == 'left' else 'ขวา'
            return f'กำลังหมุนหาทาง{direction}ทีละช่วง'
        if self.search_phase == 'checking':
            return 'หยุดดูทาง · ยืนยันด้านที่โล่งหรือทางเดินหน้า 3 เฟรมใหม่'
        if self.search_phase == 'waiting':
            return 'หยุดก่อนหมุนหาทาง · รอภาพใหม่หลังหยุด'
        return self.failure

    def acknowledge_stop(self, now):
        if self.search_phase in ('waiting', 'checking') and self.stopped_at is None:
            self.stopped_at = now

    def _search(self, sides, sequence, now, received_at):
        if self.search_phase == 'turning':
            if now < self.turn_until:
                self.sequence = sequence
                return self.command
            self.search_phase = 'checking'
            self.stopped_at = None
            self.candidate, self.count = None, 0
            self.sequence = sequence
            self.command = 'stop'
            return self.command
        if (self.stopped_at is None or received_at is None
                or not math.isfinite(received_at) or not self.stopped_at < received_at <= now
                or sequence <= self.sequence):
            return 'stop'
        self.sequence = sequence
        left, right = sides.get('left'), sides.get('right')
        desired = None
        if type(left) is bool and type(right) is bool:
            if not left and not right:
                desired = 'forward'
            elif left and not right:
                desired = 'right'
            elif right and not left:
                desired = 'left'
        if desired is not None:
            if self.candidate != desired:
                self.candidate, self.count = desired, 1
            else:
                self.count += 1
            if self.count >= 3:
                self.search_phase = None
                self.candidate = self.command = desired
                return self.command
            return 'stop'
        self.candidate, self.count = None, 0
        self.search_phase = 'turning'
        self.turn_until = now + TURN_SECONDS
        self.command = self.search_direction
        return self.command

    def decide(self, sides: dict, sequence: int, *, scores=None, now=None, received_at=None,
               fresh_seconds=3.0) -> str:
        if self.search_phase is not None:
            return self._search(sides, sequence, now, received_at)
        if self.sequence is not None and sequence <= self.sequence:
            return self.command
        left, right = sides.get('left'), sides.get('right')
        unknown = type(left) is not bool or type(right) is not bool
        blocked = left is True and right is True
        direction = None
        if unknown:
            self.sequence = sequence
            self.command, self.candidate, self.count = 'stop', None, 0
            if (left is None and right is None and now is not None
                    and received_at is not None and math.isfinite(received_at)
                    and 0 <= now - received_at < fresh_seconds):
                if (self.yellow_last_frame is None or received_at <= self.yellow_last_frame
                        or received_at - self.yellow_last_frame >= fresh_seconds):
                    self.yellow_since = now
                self.yellow_last_frame = received_at
                if now - self.yellow_since >= YELLOW_HOLD_SECONDS:
                    self.reset()
                    self.sequence = sequence
                    self.search_phase = 'waiting'
                    self.search_direction = 'right'
            else:
                self.yellow_since = self.yellow_last_frame = None
            return 'stop'
        self.yellow_since = self.yellow_last_frame = None
        if blocked and isinstance(scores, dict):
            values = [scores.get(side) for side in ('left', 'right')]
            if all(type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1
                   for value in values):
                direction = 'left' if values[0] < values[1] else 'right'
        if direction is not None and now is not None:
            self.reset()
            self.sequence = sequence
            self.search_phase = 'waiting'
            self.search_direction = direction
            return 'stop'
        if type(left) is not bool or type(right) is not bool or (left and right):
            self.reset()
            self.sequence = sequence
            return "stop"
        self.sequence = sequence
        if left:
            desired = "right"
        elif right:
            desired = "left"
        else:
            desired = "forward"
        if desired != self.candidate:
            self.candidate, self.count = desired, 1
        else:
            self.count += 1
        if self.count >= 3:
            self.command = desired
        elif desired != self.command:
            self.command = "stop"
        return self.command
