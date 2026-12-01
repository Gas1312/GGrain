import pygame

R36S_BTN_MAP = {
    0: "B",
    1: "A",
    2: "X",
    3: "Y",
    4: "L2",
    5: "R2",
    6: "L1",
    7: "R1",
    8: "UP",
    9: "DOWN",
    10: "LEFT",
    11: "RIGHT",
    12: "SELECT",
    13: "START",
    14: "L3",
    15: "R3",
    16: "FN",
}

PC_KEY_MAP = {
    pygame.K_UP: "UP",
    pygame.K_DOWN: "DOWN",
    pygame.K_LEFT: "LEFT",
    pygame.K_RIGHT: "RIGHT",
    pygame.K_z: "A",
    pygame.K_x: "B",
    pygame.K_a: "X",
    pygame.K_s: "Y",
    pygame.K_q: "L1",
    pygame.K_w: "R1",
    pygame.K_1: "L2",
    pygame.K_2: "R2",
    pygame.K_RSHIFT: "SELECT",
    pygame.K_BACKSPACE: "SELECT",
    pygame.K_RETURN: "START",
}

DEADZONE = 0.18


class InputHandler:
    """Gestisce gamepad R36S, tastiera PC di test, auto-repeat D-Pad e combo di sistema."""

    def __init__(self):
        pygame.joystick.init()
        self.joy = None
        self.joy_name = "KEYBOARD (PC)"
        self._init_joystick()

        self.held = set()
        self.just_pressed = set()
        self.just_released = set()
        self.raw_buttons_held = set()

        self.lx = 0.0
        self.ly = 0.0
        self.rx = 0.0
        self.ry = 0.0

        self.debug_mode = False
        self._debug_combo_locked = False
        self._repeat_timers = {}

    def _init_joystick(self):
        if pygame.joystick.get_count() > 0:
            self.joy = pygame.joystick.Joystick(0)
            self.joy.init()
            self.joy_name = self.joy.get_name()

    @staticmethod
    def _apply_deadzone(val, dz=DEADZONE):
        if abs(val) < dz:
            return 0.0
        sign = 1.0 if val > 0 else -1.0
        return sign * ((abs(val) - dz) / (1.0 - dz))

    def update(self, dt):
        """Aggiorna lo stato input a 30 FPS con auto-repeat sul D-Pad."""
        if self.joy is None and pygame.joystick.get_count() > 0:
            self._init_joystick()

        prev_held = set(self.held)
        self.just_pressed.clear()
        self.just_released.clear()

        joy_logical = set()
        self.raw_buttons_held.clear()

        if self.joy is not None:
            try:
                num_btns = self.joy.get_numbuttons()
                for b_id in range(num_btns):
                    if self.joy.get_button(b_id):
                        self.raw_buttons_held.add(b_id)
                        if b_id in R36S_BTN_MAP:
                            joy_logical.add(R36S_BTN_MAP[b_id])

                if self.joy.get_numhats() > 0:
                    hx, hy = self.joy.get_hat(0)
                    if hy == 1:
                        joy_logical.add("UP")
                    elif hy == -1:
                        joy_logical.add("DOWN")
                    if hx == -1:
                        joy_logical.add("LEFT")
                    elif hx == 1:
                        joy_logical.add("RIGHT")

                n_axes = self.joy.get_numaxes()
                self.lx = -self._apply_deadzone(self.joy.get_axis(0)) if n_axes > 0 else 0.0
                self.ly = -self._apply_deadzone(self.joy.get_axis(1)) if n_axes > 1 else 0.0
                self.rx = self._apply_deadzone(self.joy.get_axis(2)) if n_axes > 2 else 0.0
                self.ry = -self._apply_deadzone(self.joy.get_axis(3)) if n_axes > 3 else 0.0
            except pygame.error:
                self.joy = None
                self.joy_name = "KEYBOARD (PC)"
                self.lx = self.ly = self.rx = self.ry = 0.0

        keys = pygame.key.get_pressed()
        key_logical = set()
        for k_code, name in PC_KEY_MAP.items():
            if keys[k_code]:
                key_logical.add(name)

        self.held = joy_logical | key_logical
        self.just_pressed = self.held - prev_held
        self.just_released = prev_held - self.held

        # Auto-repeat D-Pad (disabilitato con SELECT premuto per evitare salti doppi sulla croce)
        if "SELECT" in self.held:
            self._repeat_timers.clear()
        else:
            for direction in ("UP", "DOWN", "LEFT", "RIGHT"):
                if direction in self.held:
                    if direction in self.just_pressed:
                        self._repeat_timers[direction] = 0.28
                    else:
                        self._repeat_timers[direction] = self._repeat_timers.get(direction, 0.28) - dt
                        if self._repeat_timers[direction] <= 0.0:
                            self.just_pressed.add(direction)
                            self._repeat_timers[direction] = 0.075
                else:
                    self._repeat_timers.pop(direction, None)

        # Combo fissa diagnostica: L2 + R2 + SELECT oppure F12
        combo_debug = ({"L2", "R2", "SELECT"}.issubset(self.held)) or bool(keys[pygame.K_F12])
        if combo_debug and not self._debug_combo_locked:
            self.debug_mode = not self.debug_mode
            self._debug_combo_locked = True
        elif not combo_debug:
            self._debug_combo_locked = False

    def is_held(self, name):
        return name in self.held

    def pressed(self, name):
        return name in self.just_pressed

    def released(self, name):
        return name in self.just_released

    def exit_combo_active(self):
        return "SELECT" in self.held and ("START" in self.held or "FN" in self.held)
