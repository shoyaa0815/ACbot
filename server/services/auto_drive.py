import asyncio
from contextlib import suppress
import logging
import time

import httpx

from server.ai_brain.navigation import Navigation
from server.ai_brain.target_approach import TargetApproach, FRESH_SECONDS as TARGET_FRESH_SECONDS
from server.services.camera_stream import FRESH_SECONDS

logger = logging.getLogger(__name__)
HEARTBEAT_SECONDS = 0.6
TARGET_RETRY_SECONDS = 2.0
READY_POLL_SECONDS = 1.0
SEARCH_TURN_PWM = 230
ALIGN_TURN_PWM = 230


class AutoDrive:
    def __init__(self, camera, vision, control, objects=None):
        self.camera, self.vision, self.control = camera, vision, control
        self.objects = objects
        self.mode = 'navigation'
        self.target_retry_after = 0.0
        self.turn_sent = None
        self.navigation = Navigation()
        self.approach = TargetApproach()
        self.owner = None
        self.enabled = False
        self.reason = 'ปิดโหมดอัตโนมัติ'
        self.last_heartbeat = 0
        self.lock = asyncio.Lock()
        self.client = None
        self.task = None
        self.ready_task = None
        self.remote_ready = False
        self.ready_token = None
        self.ready_consumed = False

    async def start(self):
        if self.task is None:
            self.client = httpx.AsyncClient(timeout=0.4, trust_env=False)
            self.task = asyncio.create_task(self._run(), name='auto-drive')
            self.ready_task = asyncio.create_task(self._watch_ready(), name='robot-ready')

    async def stop(self):
        if self.ready_task is not None:
            self.ready_task.cancel()
            with suppress(asyncio.CancelledError):
                await self.ready_task
            self.ready_task = None
        if self.task is not None:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
            self.task = None
        if self.client is not None:
            await self.disable('Server หยุดทำงาน')
            await self.client.aclose()
            self.client = None

    def observation(self):
        result = self.vision.snapshot()
        now = time.monotonic()
        fresh = (self.camera.connected and self.camera.last_frame_at is not None
                 and now - self.camera.last_frame_at < FRESH_SECONDS
                 and result.get('state') in ('ready', 'unknown')
                 and result.get('age_seconds') is not None
                 and 0 <= result['age_seconds'] < FRESH_SECONDS
                 and result.get('sequence', -1) >= 0)
        return result, fresh

    def status(self, viewer):
        _, fresh = self.observation()
        robot = self.control.robot
        return {
            'enabled': self.enabled,
            'is_owner': self.owner is viewer,
            'can_start': bool(robot.url) and fresh and self.control.owner is None,
            'mode': self.mode,
            'target_phase': self.approach.phase if self.mode == 'target' else None,
            'near_target': self.enabled and self.mode == 'target' and self.approach.near_target,
            'target_label': (self.approach.target or {}).get('target_label'),
            'configured': bool(robot.url),
            'auto_start_token': (self.ready_token if self.remote_ready and not self.ready_consumed
                                 and not self.enabled and self.control.owner is None else None),
            'robot_online': robot.online,
            'command': robot.command,
            'reason': self.reason,
            'search_phase': self.navigation.search_phase,
            'busy': self.control.owner is not None,
        }

    async def _watch_ready(self):
        while True:
            await self.poll_ready()
            await asyncio.sleep(READY_POLL_SECONDS)

    async def poll_ready(self):
        self.remote_ready = False
        if self.client is None or not self.control.robot.url:
            return
        try:
            response = await asyncio.wait_for(self.client.get(f'{self.control.robot.url}/ready'), .4)
            response.raise_for_status()
            token = response.text
            if not token.isascii() or not token.isdecimal() or len(token) > 10:
                return
            if self.ready_token is not None and token != self.ready_token:
                self.ready_consumed = False
            self.ready_token = token
            self.remote_ready = True
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, AttributeError, TimeoutError):
            pass

    async def enable_ready(self, owner, token):
        if not self.remote_ready or self.ready_consumed or token != self.ready_token:
            return 'สัญญาณพร้อมใช้งานถูกใช้แล้วหรือไม่ตรงกับบอร์ด'
        self.ready_consumed = True
        return await self.enable(owner)

    def target_observation(self):
        result = self.objects.snapshot() if self.objects is not None else {}
        now = time.monotonic()
        age = result.get('age_seconds')
        fresh = (self.camera.connected and self.camera.last_frame_at is not None
                 and 0 <= now - self.camera.last_frame_at < TARGET_FRESH_SECONDS
                 and result.get('state') == 'ready' and age is not None
                 and 0 <= age < TARGET_FRESH_SECONDS and result.get('sequence', -1) >= 0)
        return result, fresh

    async def enable(self, owner):
        async with self.lock:
            if self.enabled:
                return 'โหมดอัตโนมัติถูกใช้งานอยู่'
            _, fresh = self.observation()
            if not fresh:
                return 'ต้องมีภาพและผลวิเคราะห์สดก่อนเริ่ม'
            if not self.control.robot.url:
                return 'ยังไม่ตั้งค่า ROBOT_URL'
            if not self.control.claim(owner):
                return 'มีผู้ควบคุมรถอยู่แล้ว'
            self.ready_consumed = True
            if not await self.control.send(owner, self.client, 'stop'):
                await self.control.release(owner, self.client)
                self.reason = 'บอร์ดไม่ยืนยันหยุด · เริ่มโหมดไม่ได้'
                return self.reason
            observation, fresh = self.observation()
            if not fresh:
                await self.control.release(owner, self.client)
                return 'ผลวิเคราะห์เก่าระหว่างเริ่ม · กรุณาลองใหม่'
            self.navigation.reset()
            self.navigation.sequence = observation['sequence']
            self.approach.reset()
            target, _ = self.target_observation()
            self.approach.sequence = target.get('sequence', -1)
            self.approach.acknowledge_stop(time.monotonic())
            self.mode = 'navigation'
            self.target_retry_after = 0.0
            self.turn_sent = None
            self.owner = owner
            self.enabled = True
            self.last_heartbeat = time.monotonic()
            self.reason = 'เปิดโหมด · รอยืนยันทิศทางและเฝ้าหาเป้าหมาย 3 เฟรมใหม่'
            return None

    def heartbeat(self, owner):
        if self.owner is owner:
            self.last_heartbeat = time.monotonic()

    async def _disable(self, reason):
        self.ready_consumed = True
        owner = self.owner
        self.enabled = False
        self.owner = None
        self.navigation.reset()
        self.approach.reset()
        self.target_retry_after = 0.0
        self.turn_sent = None
        self.reason = reason
        if owner is not None:
            confirmed = await self.control.release(owner, self.client)
            if confirmed is False:
                self.reason += ' · ส่งหยุดไม่ได้ ยังไม่ยืนยันว่ารถหยุดแล้ว'

    async def disable(self, reason, owner=None):
        async with self.lock:
            if owner is None or self.owner is owner:
                await self._disable(reason)

    async def emergency_stop(self):
        async with self.lock:
            await self._disable('กดหยุด · ปิดโหมดอัตโนมัติ')
            success = await self.control.emergency_stop(self.client)
            if not success:
                self.reason = 'ส่งหยุดไม่ได้ · ยังไม่ยืนยันว่ารถหยุดแล้ว'

    async def _resume_navigation(self, reason=None):
        # Stop the approach before handing control back to obstacle navigation.
        _, fresh = self.observation()
        if not fresh:
            await self._disable('เป้าหมายหายและผลวิเคราะห์ทางไม่พร้อม · ต้องกดเริ่มใหม่')
            return
        if not await self.control.send(self.owner, self.client, 'stop'):
            await self._disable('บอร์ดไม่ยืนยันหยุด · กลับไปค้นหาไม่ได้')
            return
        observation, fresh = self.observation()
        if not fresh:
            await self._disable('ผลวิเคราะห์ทางเก่าระหว่างหยุด · ต้องกดเริ่มใหม่')
            return
        self.navigation.reset()
        self.navigation.sequence = observation['sequence']
        self.approach.reset()
        target, _ = self.target_observation()
        self.approach.sequence = target.get('sequence', -1)
        self.approach.acknowledge_stop(time.monotonic())
        self.mode = 'navigation'
        self.turn_sent = None
        self.target_retry_after = time.monotonic() + TARGET_RETRY_SECONDS if reason else 0.0
        self.reason = (reason + ' · พักการจับเป้าหมาย 2 วินาที' if reason else
                       'เป้าหมายหลุด · กลับไปขับค้นหาตามเดิม รอยืนยันทิศทาง 3 เฟรมใหม่')

    async def _send_drive(self, command):
        deadline = None
        turn_pwm = None
        if command in ('left', 'right'):
            turn_pwm = (ALIGN_TURN_PWM if self.mode == 'target' and self.approach.phase == 'aligning'
                        else SEARCH_TURN_PWM)
            if self.mode == 'target':
                deadline = self.approach.until or self.approach.avoidance.turn_until
            elif self.navigation.search_phase == 'turning':
                deadline = self.navigation.turn_until
        if deadline is not None:
            pulse = (self.mode, command, deadline, turn_pwm)
            if self.turn_sent == pulse:
                return True
            duration_ms = max(1, min(450, round((deadline - time.monotonic()) * 1000)))
            success = await self.control.send(self.owner, self.client, command,
                                              duration_ms=duration_ms, turn_pwm=turn_pwm)
            if success:
                self.turn_sent = pulse
            return success
        self.turn_sent = None
        if turn_pwm is not None:
            return await self.control.send(self.owner, self.client, command, turn_pwm=turn_pwm)
        return await self.control.send(self.owner, self.client, command)

    async def tick(self):
        async with self.lock:
            if not self.enabled:
                return
            if time.monotonic() - self.last_heartbeat >= HEARTBEAT_SECONDS:
                await self._disable('Dashboard ขาดการติดต่อ · ต้องกดเริ่มใหม่')
                return
            result, fresh = (self.target_observation() if self.mode == 'target' else self.observation())
            if not fresh or self.control.owner is not self.owner:
                await self._disable('ภาพ/ผลวิเคราะห์ไม่พร้อม · ต้องกดเริ่มใหม่')
                return
            if self.mode == 'navigation':
                target, target_fresh = self.target_observation()
                watch = target_fresh and time.monotonic() >= self.target_retry_after
                if self.approach.observe(target if watch else {}, time.monotonic()):
                    self.mode = 'target'
                    self.navigation.reset()
                    self.approach.stopped_at = None
                    self.approach.phase = 'observing'
                    self.approach.reason = 'ยืนยันเป้าหมายครบ 3 เฟรม · หยุดรอภาพใหม่ก่อนเข้าหา'
                    if not await self.control.send(self.owner, self.client, 'stop'):
                        await self._disable('บอร์ดไม่ตอบรับ · ต้องกดเริ่มใหม่')
                        return
                    self.approach.acknowledge_stop(time.monotonic())
                    self.reason = self.approach.reason
                    return
            if self.mode == 'target':
                command = self.approach.decide(result, time.monotonic())
                if self.approach.phase in ('lost', 'replan'):
                    await self._resume_navigation(self.approach.reason if self.approach.phase == 'replan' else None)
                    return
                if not await self._send_drive(command):
                    await self._disable('บอร์ดไม่ตอบรับ · ต้องกดเริ่มใหม่')
                    return
                if command == 'stop':
                    self.approach.acknowledge_stop(time.monotonic())
                if self.approach.phase == 'arrived':
                    latest, fresh = self.target_observation()
                    if (not fresh or self.control.owner is not self.owner
                            or time.monotonic() - self.last_heartbeat >= HEARTBEAT_SECONDS):
                        await self._disable('ข้อมูลหรือการควบคุมไม่พร้อมก่อนหยิบ · ต้องกดเริ่มใหม่')
                        return
                    command = self.approach.decide(latest, time.monotonic())
                    if self.approach.phase in ('lost', 'replan'):
                        await self._resume_navigation(self.approach.reason if self.approach.phase == 'replan' else None)
                        return
                    if self.approach.phase != 'arrived':
                        if not await self._send_drive(command):
                            await self._disable('บอร์ดไม่ตอบรับ · ต้องกดเริ่มใหม่')
                            return
                        if command == 'stop':
                            self.approach.acknowledge_stop(time.monotonic())
                        self.reason = self.approach.reason
                        return
                    # End the drive session before dispatch, even if the acknowledgement is lost.
                    owner = self.owner
                    self.enabled = False
                    self.ready_consumed = True
                    self.owner = None
                    self.approach.phase = 'grab_sent'
                    try:
                        success = await self.control.send(owner, self.client, 'grab')
                    finally:
                        await self.control.release(owner, self.client, send_stop=False)
                    self.reason = ('ส่งคำสั่งหยิบแล้ว · จบโหมดอัตโนมัติ' if success else
                                   'ไม่ยืนยันการรับ grab · จบโหมดและไม่ส่งซ้ำ')
                    return
                label = (self.approach.target or {}).get('target_label', '')
                self.reason = self.approach.reason + (f' · {label}' if label else '')
                return
            command = self.navigation.decide(
                result.get('sides', {}), result['sequence'],
                scores=result.get('obstacle_scores'), now=time.monotonic(),
                received_at=result.get('received_at'), fresh_seconds=FRESH_SECONDS)
            if self.navigation.failure:
                await self._disable(self.navigation.failure)
                return
            if not await self._send_drive(command):
                await self._disable('บอร์ดไม่ตอบรับ · ต้องกดเริ่มใหม่')
                return
            if command == 'stop':
                self.navigation.acknowledge_stop(time.monotonic())
            if self.navigation.search_phase is not None:
                self.reason = self.navigation.search_reason
                return
            sides = result.get('sides', {})
            if command == 'stop':
                if any(type(sides.get(side)) is not bool for side in ('left', 'right')):
                    self.reason = ('เหลืองทั้งสองข้าง · หยุดรอครบ 3 วินาทีก่อนหาทาง'
                                   if self.navigation.yellow_since is not None else
                                   'หยุดรอ · ยังประเมินไม่ได้')
                elif sides.get('left') and sides.get('right'):
                    self.reason = 'หยุดรอ · พบสิ่งกีดขวางทั้งสองด้าน'
                else:
                    self.reason = 'หยุดรอ · ยืนยันทิศทาง 3 เฟรมใหม่'
            else:
                self.reason = {'forward': 'เดินหน้า · ยังไม่พบสิ่งกีดขวางในกรอบ',
                               'left': 'เลี้ยวซ้าย · พบสิ่งกีดขวางด้านขวา',
                               'right': 'เลี้ยวขวา · พบสิ่งกีดขวางด้านซ้าย'}[command]

    async def _run(self):
        try:
            while True:
                try:
                    await self.tick()
                except Exception:
                    logger.exception('Automatic driving failed')
                    await self.disable('ระบบขับผิดพลาด · ต้องกดเริ่มใหม่')
                await asyncio.sleep(0.1)
        finally:
            await self.disable('ระบบขับหยุดทำงาน')
