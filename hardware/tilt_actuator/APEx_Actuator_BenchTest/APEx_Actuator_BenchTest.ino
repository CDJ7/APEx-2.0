/*
  APEx 2.0 - Damaged-parts plate actuator: BENCH TEST
  Board : Arduino UNO R4 WiFi
  Driver: BTS7960 / IBT-2 (HiLetgo)
  Motor : 12 V two-wire linear actuator (Justech), powered via USB-C PD trigger

  Wiring (IBT-2 8-pin header -> UNO R4 WiFi)
    RPWM -> D5      LPWM -> D6      R_EN -> D7      L_EN -> D8
    VCC  -> 5V      GND  -> GND     R_IS, L_IS -> not connected (optional: A0 / A1, see CURRENT_SENSE)
  Motor power: PD trigger + -> B+, PD trigger - -> B-, actuator wires -> M+ / M-

  Serial Monitor: 115200 baud, any line ending.
  Commands (one letter, then Enter):
    b or e FULL EXTEND with one press   (direction B, LPWM side - confirmed moving on the bench)
    a or r FULL RETRACT with one press  (direction A, RPWM side)
    s      STOP immediately (also: any key while moving stops it)
    + / -  full-stroke run time longer / shorter by 1 s
    > / <  speed (PWM) higher / lower (80 .. 255)
    ?      print status      h  help
  A full move runs for strokeMs. The actuator's own internal limit switch stops the motor at the
  end of travel, so running a little past the end is normal. Set strokeMs = measured stroke time + ~2 s.

  Safety behaviour
    - Every move is time-limited (jog time, and never longer than MAX_RUN_MS).
    - Soft start: PWM ramps up over RAMP_MS (limits inrush that can trip a power bank).
    - Direction changes need DIRECTION_PAUSE_MS of rest.
    - Any received character while moving = stop (except while ramping it is still a stop).
    - Driver is disabled (both EN low) whenever the motor is not commanded.
*/

// ---------- pins ----------
const byte RPWM = 5;
const byte LPWM = 6;
const byte R_EN = 7;
const byte L_EN = 8;

// ---------- optional current sense (wire R_IS -> A0, L_IS -> A1 first) ----------
#define CURRENT_SENSE 0          // set to 1 only after R_IS/L_IS are wired to A0/A1
const byte R_IS_PIN = A0;
const byte L_IS_PIN = A1;

// ---------- tuning ----------
const unsigned long MAX_RUN_MS          = 30000;  // hard limit for any single move
const unsigned long RAMP_MS             = 300;    // soft-start duration
const unsigned long DIRECTION_PAUSE_MS  = 750;    // rest between moves
const unsigned long STATUS_EVERY_MS     = 250;    // progress print while moving

unsigned long strokeMs = 15000; // full-stroke run time: SET TO measured stroke time + ~2 s
int           pwmMax   = 220;   // 0..255

const char EXTEND_DIR  = 'b';   // direction that extends (tilts the plate up) - confirmed 'b'
const char RETRACT_DIR = 'a';

// ---------- state ----------
enum State { IDLE, RUNNING };
State state = IDLE;
char  dir = ' ';                // 'a' or 'b'
unsigned long moveStart = 0, lastStop = 0, lastStatus = 0;
unsigned long moveCount = 0;

// ------------------------------------------------------------------
void driverOff() {
  analogWrite(RPWM, 0);
  analogWrite(LPWM, 0);
  digitalWrite(R_EN, LOW);
  digitalWrite(L_EN, LOW);
}

void stopMotor(const char *reason) {
  bool wasRunning = (state == RUNNING);
  driverOff();
  state = IDLE;
  if (wasRunning) {
    lastStop = millis();
    Serial.print(F("[")); Serial.print(millis()); Serial.print(F(" ms] STOP ("));
    Serial.print(reason); Serial.print(F(") after "));
    Serial.print(lastStop - moveStart); Serial.println(F(" ms"));
  } else {
    Serial.print(F("Motor OFF (")); Serial.print(reason); Serial.println(F(")"));
  }
}

void startMove(char d) {
  if (state == RUNNING) { Serial.println(F("Already moving - send 's' first")); return; }
  unsigned long sinceStop = millis() - lastStop;
  if (moveCount > 0 && sinceStop < DIRECTION_PAUSE_MS) {
    Serial.print(F("Wait ")); Serial.print(DIRECTION_PAUSE_MS - sinceStop); Serial.println(F(" ms before the next move"));
    return;
  }
  // both PWM low first, then enable the half-bridges
  analogWrite(RPWM, 0);
  analogWrite(LPWM, 0);
  digitalWrite(R_EN, HIGH);
  digitalWrite(L_EN, HIGH);

  dir = d; state = RUNNING; moveStart = millis(); lastStatus = 0; moveCount++;
  Serial.print(F("[")); Serial.print(moveStart); Serial.print(F(" ms] START direction "));
  Serial.print(d == EXTEND_DIR ? F("EXTEND") : F("RETRACT"));
  Serial.print(F("  run ")); Serial.print(min(strokeMs, MAX_RUN_MS));
  Serial.print(F(" ms  PWM ")); Serial.println(pwmMax);
  Serial.println(F("   (press the power bank button first so it is awake; any key = stop)"));
}

void updateMotor() {
  if (state != RUNNING) return;
  unsigned long t = millis() - moveStart;
  if (t >= min(strokeMs, MAX_RUN_MS)) { stopMotor("full stroke time reached"); return; }

  // soft start
  int pwm = (t < RAMP_MS) ? (int)((long)pwmMax * t / RAMP_MS) : pwmMax;
  if (dir == 'a') { analogWrite(LPWM, 0); analogWrite(RPWM, pwm); }
  else            { analogWrite(RPWM, 0); analogWrite(LPWM, pwm); }

  if (millis() - lastStatus >= STATUS_EVERY_MS) {
    lastStatus = millis();
    Serial.print(F("   t=")); Serial.print(t); Serial.print(F(" ms  pwm=")); Serial.print(pwm);
#if CURRENT_SENSE
    // IBT-2 IS pins: raw ADC only. Convert to amps after calibrating against a meter.
    Serial.print(F("  R_IS=")); Serial.print(analogRead(R_IS_PIN));
    Serial.print(F("  L_IS=")); Serial.print(analogRead(L_IS_PIN));
#endif
    Serial.println();
  }
}

void printStatus() {
  Serial.println(F("---- status ----"));
  Serial.print(F("state: ")); Serial.println(state == RUNNING ? F("RUNNING") : F("IDLE"));
  Serial.print(F("full-stroke run time: ")); Serial.print(strokeMs); Serial.println(F(" ms"));
  Serial.print(F("speed PWM: ")); Serial.print(pwmMax); Serial.println(F(" / 255"));
  Serial.print(F("moves since reset: ")); Serial.println(moveCount);
  Serial.print(F("R_EN/L_EN: ")); Serial.print(digitalRead(R_EN)); Serial.print('/'); Serial.println(digitalRead(L_EN));
}

void printHelp() {
  Serial.println(F("APEx 2.0 actuator bench test - commands:"));
  Serial.println(F("  b (or e) = FULL EXTEND   a (or r) = FULL RETRACT   s = STOP (any key also stops)"));
  Serial.println(F("  + / - = full-stroke time +/- 1 s   > / < = speed   ? = status   h = help"));
}

void handleCommand(char c) {
  if (state == RUNNING) {             // any key while moving stops the motor
    stopMotor("user key");
    return;
  }
  switch (c) {
    case 'b': case 'B': case 'e': case 'E': startMove(EXTEND_DIR); break;
    case 'a': case 'A': case 'r': case 'R': startMove(RETRACT_DIR); break;
    case 's': case 'S': stopMotor("user 's'"); break;
    case '+': strokeMs = min(strokeMs + 1000, MAX_RUN_MS); Serial.print(F("full-stroke time = ")); Serial.print(strokeMs); Serial.println(F(" ms")); break;
    case '-': strokeMs = (strokeMs > 2000) ? strokeMs - 1000 : 1000; Serial.print(F("full-stroke time = ")); Serial.print(strokeMs); Serial.println(F(" ms")); break;
    case '>': pwmMax = min(pwmMax + 25, 255); Serial.print(F("PWM = ")); Serial.println(pwmMax); break;
    case '<': pwmMax = max(pwmMax - 25, 80);  Serial.print(F("PWM = ")); Serial.println(pwmMax); break;
    case '?': printStatus(); break;
    case 'h': case 'H': printHelp(); break;
    default:
      Serial.print(F("Unknown command '")); Serial.print(c); Serial.println(F("' - send h for help"));
  }
}

void setup() {
  // outputs low BEFORE they become outputs, so the driver never twitches at boot
  digitalWrite(RPWM, LOW); digitalWrite(LPWM, LOW);
  digitalWrite(R_EN, LOW); digitalWrite(L_EN, LOW);
  pinMode(RPWM, OUTPUT); pinMode(LPWM, OUTPUT);
  pinMode(R_EN, OUTPUT); pinMode(L_EN, OUTPUT);
  driverOff();

  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { }   // R4: wait briefly for the Serial Monitor
  Serial.println();
  Serial.println(F("APEx 2.0 actuator bench test ready (UNO R4 WiFi + BTS7960)"));
  printHelp();
  printStatus();
}

void loop() {
  updateMotor();
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r' || c == ' ') continue;   // ignore line endings
    handleCommand(c);
  }
}
