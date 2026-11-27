#include <WebServer.h>
#include <ArduinoJson.h>
#include <esp_random.h>

WebServer server(80);
unsigned long lastCommandTime = 0;
bool timedTurnActive = false;
unsigned long turnStartedAt = 0;
unsigned long turnDurationMs = 0;
bool remoteLoopReady = false;
unsigned long remoteBootId = 0;
const unsigned long DEFAULT_TURN_PWM = 205;

void inputCommand() {
  JsonDocument data;

  deserializeJson(data, server.arg("plain"));
  String command = data["command"] | "stop";

  timedTurnActive = false;
  stopMotor();
  bool hasTurnPwm = !data["turn_pwm"].isNull();
  unsigned long turnPwm = data["turn_pwm"] | DEFAULT_TURN_PWM;
  if (hasTurnPwm && (!data["turn_pwm"].is<unsigned long>() || turnPwm == 0 || turnPwm > 255 ||
                     (command != "left" && command != "right"))) {
    server.send(400, "text/plain", "Invalid turn_pwm");
    return;
  }
  bool hasDuration = !data["duration_ms"].isNull();
  unsigned long durationMs = data["duration_ms"] | 0UL;
  if (hasDuration && (!data["duration_ms"].is<unsigned long>() || durationMs == 0 || durationMs > 450 ||
                      (command != "left" && command != "right"))) {
    server.send(400, "text/plain", "Invalid duration_ms");
    return;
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

void startRemote() {
  remoteLoopReady = false;
  server.on("/command", HTTP_POST, inputCommand);
  server.on("/ready", HTTP_GET, []() {
    if (!remoteLoopReady) {
      server.send(503, "text/plain", "not_ready");
      return;
    }
    char bootId[16];
    snprintf(bootId, sizeof(bootId), "%lu", remoteBootId);
    server.send(200, "text/plain", bootId);
  });
  server.begin();
}

void loopRemote() {
  if (!remoteLoopReady) {
    remoteBootId = esp_random();
    remoteLoopReady = true;
  }
  server.handleClient();
  if (timedTurnActive && millis() - turnStartedAt >= turnDurationMs) {
    timedTurnActive = false;
    stopMotor();
  }
  if (millis() - lastCommandTime >= 500) {
    timedTurnActive = false;
    stopMotor();
  }
}
