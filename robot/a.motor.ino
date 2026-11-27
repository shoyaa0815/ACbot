const int motorF_L = 13;
const int motorF_R = 14;

const int motorB_L = 26;
const int motorB_R = 27;

const int ENA = 18;
const int ENB = 19;

int speed = 200;

void setMotor() {
  pinMode(motorF_L, OUTPUT);
  pinMode(motorF_R, OUTPUT);
  pinMode(motorB_L, OUTPUT);
  pinMode(motorB_R, OUTPUT);

  pinMode(ENA, OUTPUT);
  pinMode(ENB, OUTPUT);

  analogWriteFrequency(ENA, 5000);
  analogWriteFrequency(ENB, 5000);
  analogWriteResolution(ENA, 8);
  analogWriteResolution(ENB, 8);

  stopMotor();
}

void setSpeed(int s) {
  s = constrain(s, 0, 255);
  analogWrite(ENA, s);
  analogWrite(ENB, s);
}

//0-255
void forward(int s) {
  digitalWrite(motorF_L, 1);
  digitalWrite(motorF_R, 1);

  digitalWrite(motorB_L, 0);
  digitalWrite(motorB_R, 0);

  setSpeed(s);
}

void forward() {
  forward(speed);
}

void backward(int s) {
  digitalWrite(motorB_L, 1);
  digitalWrite(motorB_R, 1);

  digitalWrite(motorF_L, 0);
  digitalWrite(motorF_R, 0);

  setSpeed(s);
}

void backward() {
  backward(speed);
}

void spin_right(int s) {
  digitalWrite(motorF_L, 1);
  digitalWrite(motorB_L, 0);

  digitalWrite(motorF_R, 0);
  digitalWrite(motorB_R, 1);

  setSpeed(s);
}

void spin_right() {
  spin_right(speed);
}

void spin_left(int s) {
  digitalWrite(motorF_L, 0);
  digitalWrite(motorB_L, 1);

  digitalWrite(motorF_R, 1);
  digitalWrite(motorB_R, 0);

  setSpeed(s);
}

void spin_left() {
  spin_left(speed);
}


void stopMotor() {
  setSpeed(0);

  digitalWrite(motorF_L, 0);
  digitalWrite(motorF_R, 0);

  digitalWrite(motorB_L, 0);
  digitalWrite(motorB_R, 0);
}
