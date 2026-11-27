void arm1_f() {
  for (int angle = 170; angle >= 60; --angle) {
    servo0(angle);
    delay(20);
  }
}

void arm1_b() {
  for (int angle = 100; angle <= 180; ++angle) {
    servo0(angle);
    delay(20);
  }
}

void arm2_f() {
  servo(50);
  delay(400);

  servoStop();
  delay(500);
}

void arm2_b() {
  servo(-50);
  delay(600);

  servoStop();
  delay(500);

}

void gripper_open() {
  servo2(120);
}

void gripper_close() {
  servo2(10);
}

void grab_item() {
  gripper_open();
  delay(500);
  arm1_f();
  delay(500);

  spin_left();
  delay(100);
  stopMotor();
  delay(50);

  forward(350);
  delay(100);
  stopMotor();
  gripper_close();
  delay(500);
  arm1_b();
}

void checkAll() {
  delay(500);
  arm1_b();
  delay(500);
  arm2_b();
  delay(500);
  arm2_f();
  delay(500);
  gripper_open();
  delay(500);
  gripper_close();
  delay(500);
  forward(200);
  delay(500);
  stopMotor();
  delay(500);
  backward(200);
  delay(500);
  stopMotor();
  delay(500);
  spin_left(200);
  delay(500);
  stopMotor();
  delay(500);
  spin_right(200);
  delay(1000);
  stopMotor();
  delay(500);

  spin_left(250);
  delay(5250);
  stopMotor();
  delay(500);

}
