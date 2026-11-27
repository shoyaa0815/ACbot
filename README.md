# Shocar — Demo 1

หุ่นยนต์ควบคุมผ่าน Wi-Fi พร้อมกล้อง ตรวจจับวัตถุ หลบสิ่งกีดขวาง และเข้าหาเป้าหมายเพื่อหยิบ

Demo 1: เวอร์ชันทดลองขับอัตโนมัติและหยิบวัตถุ พร้อม Dashboard สำหรับดูภาพและควบคุม

## ติดตั้งครั้งแรก

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp .env.example .env
cp robot/robot_config.example.h robot/robot_config.h
venv/bin/python scripts/download_depth_model.py
venv/bin/python scripts/download_object_model.py
```

- ใส่ Wi-Fi ใน `robot/robot_config.h` แล้วอัปโหลด `robot/robot.ino` ลงบอร์ด
- ตั้ง `ROBOT_URL` เป็น IP บอร์ด และ `CAMERA_URL` เป็นที่อยู่ IP Webcam ใน `.env`
- ให้คอม กล้อง และบอร์ดอยู่เครือข่ายเดียวกัน

## เปิดใช้งาน

```bash
venv/bin/python main.py
```

- Dashboard: http://localhost:8000/dashboard
- รีโมท: http://localhost:8000/remote

เปิด Dashboard ค้างไว้ แล้วกดปุ่มขาวบนหุ่นยนต์ เมื่อ `checkAll()` จบและภาพพร้อม จะเริ่มอัตโนมัติ
รถจะค้นหาเป้าหมาย จัดให้อยู่กลาง เข้าหาจนถึงระยะประมาณ 30 ซม. แล้วส่ง `grab` ครั้งเดียวและจบโหมด
กด **หยุด** เพื่อหยุดอัตโนมัติ หรือกด **เริ่มอัตโนมัติ** เพื่อเริ่มรอบใหม่

## จุดที่ปรับบ่อย

- `server/ai_brain/targets.json` — ประเภทเป้าหมาย
- `server/ai_brain/target_approach.py` — ระยะหยุดและเวลาหมุนจัดกลาง
- `server/services/auto_drive.py` — กำลังหมุน
- `robot/c.arm.ino` — เเขนกล

ระยะเป็นค่าประเมินจากภาพ ต้องจูนตามตำแหน่งกล้องจริง
แก้ Python หรือ `.env` ให้รีสตาร์ตเซิร์ฟเวอร์ ส่วนโค้ดใน `robot/` ต้องอัปโหลดลงบอร์ดใหม่
