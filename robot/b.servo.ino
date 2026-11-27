#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>

Adafruit_PWMServoDriver pwm(0x40);

const int SERVO_CH = 1;
const int STOP_US  = 1500;
const int RANGE_US = 400;

int servo0Angle = 100;

void servo0(int angle) {
  angle = constrain(angle, 0, 180);
  servo0Angle = angle;

  int pulse = map(angle, 0, 180, 1000, 2000);

  pwm.writeMicroseconds(0, pulse);
}

void setServo360() {
  pwm.setOscillatorFrequency(27000000);
  pwm.setPWMFreq(50);
  delay(10);

}

void servo(int speed) {
  speed = constrain(speed, -100, 100);
  int us = STOP_US + map(speed, -100, 100, -RANGE_US, RANGE_US);
  pwm.writeMicroseconds(SERVO_CH, us);
}

void servoStop() {
  pwm.writeMicroseconds(SERVO_CH, STOP_US);
}

void servo2(int angle) {
  angle = constrain(angle, 0, 180);

  int pulse = map(angle, 0, 180, 1000, 2000);

  pwm.writeMicroseconds(2, pulse);
}

void servo3(int angle) {
  angle = constrain(angle, 0, 180);

  int pulse = map(angle, 0, 180, 1000, 2000);

  pwm.writeMicroseconds(3, pulse);
}

void standbyservo() {
  delay(1000);
  arm1_b();

  servo(-50);
  delay(600);
  servoStop();
  delay(500);

  servo2(120);
  delay(500);
  servo2(20);

  delay(500);

  servo(50);
  delay(600);
  servoStop();
  delay(500);

}

void setServo() {
  Wire.begin(21, 22);

  if (!pwm.begin()) {
    Serial.println("ไม่เจอ PCA9685");
    while (true) {
      delay(1000);
    }
  }

  pwm.setPWMFreq(50);
  delay(10);

}
