const int button1 = 25;//red
const int button2 = 33;//white

bool start = false;

void set_button() {
  pinMode(button1, INPUT_PULLUP);
  pinMode(button2, INPUT_PULLUP);
}

void controller() {
  if(digitalRead(button1) == 0) {
    arm1_f();
  }else if (digitalRead(button2) == 0) {
      checkAll();

      while (true) {
        loopRemote();

      }
  }
}
