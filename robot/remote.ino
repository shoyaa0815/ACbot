#include <WebServer.h>
#include <ArduinoJson.h>
#include <esp_random.h>

WebServer server(80);

const unsigned long DEFAULT_TURN_PWM = 205;
const unsigned long MAX_TURN_DURATION_MS = 450;
const unsigned long COMMAND_TIMEOUT_MS = 500;

unsigned long lastCommandTime = 0;

bool timedTurnActive = false;
unsigned long turnStartedAt = 0;
unsigned long turnDurationMs = 0;

bool remoteLoopReady = false;
unsigned long remoteBootId = 0;

void inputCommand() {
  JsonDocument data;
  deserializeJson(data, server.arg("plain"));
  String command = data["command"] | "stop";

  // ยกเลิกหมุนเดิมและหยุดรับคำสั่งใหม่
  timedTurnActive = false;
  stopMotor();

  bool isTurnCommand = command == "left" || command == "right";
  bool hasTurnPwm = !data["turn_pwm"].isNull();
  bool hasDuration = !data["duration_ms"].isNull();
  unsigned long turnPwm = data["turn_pwm"] | DEFAULT_TURN_PWM;
  unsigned long durationMs = data["duration_ms"] | 0UL;

  // กำลังหมุน 1–/ถถ ms และใช้กับซ้าย ขวา
  if (hasTurnPwm) {
    bool validPwm = data["turn_pwm"].is<unsigned long>() && turnPwm >= 1 && turnPwm <= 255;
    if (!isTurnCommand || !validPwm) {
      server.send(400, "text/plain", "Invalid turn_pwm");
      return;
    }
  }

  // เวลาหมุน 1–450 ms และใช้กับซ้าย ขวา
  if (hasDuration) {
    bool validDuration = data["duration_ms"].is<unsigned long>() &&
                         durationMs >= 1 && durationMs <= MAX_TURN_DURATION_MS;
    if (!isTurnCommand || !validDuration) {
      server.send(400, "text/plain", "Invalid duration_ms");
      return;
    }
  }

  if (command == "forward") {
    lastCommandTime = millis();
    forward();
  }
  else if (command == "backward") {
    lastCommandTime = millis();
    backward();
  }
  else if (command == "left") {
    lastCommandTime = millis();
    spin_left(turnPwm);
  }
  else if (command == "right") {
    lastCommandTime = millis();
    spin_right(turnPwm);
  }
  else if (command == "grab") {
    lastCommandTime = millis();
    server.send(200, "text/plain", command);
    grab_item();
    return;
  }
  else {
    stopMotor();
  }

  if (hasDuration) {
    turnStartedAt = millis();
    turnDurationMs = durationMs;
    timedTurnActive = true;
  }
  server.send(200, "text/plain", command);
}

void sendRemoteReady() {
  if (!remoteLoopReady) {
    server.send(503, "text/plain", "not_ready");
    return;
  }

  // ส่งรหัสให้รู้ว่าเปิดบอร์ดรอบไหน
  server.send(200, "text/plain", String(remoteBootId));
}

void startRemote() {
  remoteLoopReady = false;
  server.on("/command", HTTP_POST, inputCommand);
  server.on("/ready", HTTP_GET, sendRemoteReady);
  server.begin();
}

void loopRemote() {
  // แจ้งพร้อมเข้าโหมด remote
  if (!remoteLoopReady) {
    remoteBootId = esp_random();
    remoteLoopReady = true;
  }

  server.handleClient();

  // ครบเวลาหมุน หยุดล้อ
  if (timedTurnActive) {
    unsigned long turnElapsed = millis() - turnStartedAt;
    if (turnElapsed >= turnDurationMs) {
      timedTurnActive = false;
      stopMotor();
    }
  }

  // ไม่มีคำสั่งขับใหม่เกิน 500 ms หยุดล้อ
  if (millis() - lastCommandTime >= COMMAND_TIMEOUT_MS) {
    timedTurnActive = false;
    stopMotor();
  }
}
