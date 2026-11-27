void setup() {
  Serial.begin(115200);

  set_button();

  setMotor();

  setServo();
  setServo360();

  // standbyservo();

  set_wifi();
  startRemote();

  // checkAll();

}

void loop() {
  // The white button runs checkAll() before entering remote mode.
  controller();
}
