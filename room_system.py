import pygame
from core_state import NUM_INSTS
from ui_core import THEMES, ROOM_Y, ROOM_H

NAME_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_- "
GRID_COLS = 13

THEME_ROLE_KEYS = ("c1_track", "c2_panel", "c3_ink", "c4_bg")
THEME_ROLE_LABELS = ("TRACK / ACCENT (C1)", "PANEL SURFACE  (C2)", "TEXT / INK     (C3)", "BACKGROUND     (C4)")
THEME_SWATCHES = (
    (  # c1_track
        (255, 68, 56), (255, 132, 36), (255, 168, 42), (0, 215, 168),
        (64, 185, 255), (105, 135, 255), (185, 95, 255), (235, 72, 135),
        (225, 228, 235), (10, 10, 12),
    ),
    (  # c2_panel
        (17, 19, 24), (20, 20, 24), (22, 17, 12), (17, 22, 27),
        (24, 14, 16), (12, 16, 26), (32, 34, 40), (218, 220, 226),
    ),
    (  # c3_ink
        (230, 232, 236), (235, 235, 240), (242, 226, 198), (200, 245, 230),
        (255, 210, 195), (22, 24, 28),
    ),
    (  # c4_bg
        (10, 11, 14), (6, 6, 8), (12, 9, 6), (10, 13, 17),
        (16, 8, 10), (8, 10, 18), (236, 238, 242),
    ),
)


class RoomSystem:
    """UP: Menu di sistema completo (BPM, Swing, Slot JSON, Rinomina LSDJ, Temi, Reset, Exit)."""

    ITEMS = (
        ("TEMPO (BPM)", "bpm"),
        ("SWING (%)", "swing"),
        ("PROJECT SLOT", "slot"),
        ("COLOR THEME", "theme"),
        ("LOAD DEMO GROOVE", "demo"),
        ("RESET PROJECT", "reset"),
        ("SHORTCUTS GUIDE", "help"),
        ("SAFE EXIT TO OS", "exit"),
    )

    def __init__(self, state, audio, ui, request_exit_cb):
        self.state = state
        self.audio = audio
        self.ui = ui
        self._request_exit = request_exit_cb
        self.cursor = 0
        self.slot_idx = 0
        self.slot_names = ["EMPTY"] * 8
        self._confirm_reset = False

        # Modale rinomina stile LSDJ
        self.renaming = False
        self.rename_buf = ""
        self.r_row = 0  # 0..2: caratteri, 3: azioni [DEL, CLR, OK]
        self.r_col = 0

        # Modale editor tema 4 colori (4 righe x [SWATCH, R, G, B])
        self.editing_theme = False
        self.theme_row = 0
        self.theme_col = 0  # 0:SWATCH, 1:R, 2:G, 3:B

        self._refresh_slot_names()

    def cancel_modals(self):
        self.renaming = False
        self.editing_theme = False
        self._confirm_reset = False

    def is_modal_open(self):
        return bool(self.renaming or self.editing_theme)

    def _refresh_slot_names(self):
        self.slot_names = [self.state.get_slot_summary(i) for i in range(8)]

    def hint_text(self):
        if self.renaming:
            return "DPAD:CHAR  A:ADD/EXEC  B:DEL  X:CANCEL  START:SAVE NAME"
        if self.editing_theme:
            return "DPAD:COL(SW/R/G/B)  A+UD:EDIT(L1:FAST)  L1/R1:PRESET  Y:RST  B:SAVE"
        _, key = self.ITEMS[self.cursor]
        if key == "slot":
            return "LR:SLOT  A:LOAD  X:SAVE  Y:RENAME  SEL+DOWN:CENTER"
        if key == "theme":
            return "LR:PRESET  A/Y:EDIT 4 COLORS  UD:MOVE  SEL+DOWN:CENTER"
        return "SEL+DOWN:CENTER  UD:MOVE  LR:ADJUST  A:EXEC  START:PLAY"

    def handle_input(self, inp):
        if self.renaming:
            self._handle_rename_modal(inp)
            return
        if self.editing_theme:
            self._handle_theme_modal(inp)
            return

        s = self.state
        if not inp.is_held("SELECT"):
            if inp.pressed("UP"):
                self.cursor = (self.cursor - 1) % len(self.ITEMS)
                self._confirm_reset = False
            elif inp.pressed("DOWN"):
                self.cursor = (self.cursor + 1) % len(self.ITEMS)
                self._confirm_reset = False

        _, key = self.ITEMS[self.cursor]

        if key == "bpm" and not inp.is_held("SELECT"):
            step = 10 if (inp.is_held("L1") or inp.is_held("L2")) else 1
            if inp.pressed("LEFT"):
                s.bpm = max(40, s.bpm - step)
            elif inp.pressed("RIGHT"):
                s.bpm = min(240, s.bpm + step)

        elif key == "swing" and not inp.is_held("SELECT"):
            if inp.pressed("LEFT"):
                s.swing = max(50, s.swing - 1)
            elif inp.pressed("RIGHT"):
                s.swing = min(75, s.swing + 1)

        elif key == "slot":
            if not inp.is_held("SELECT"):
                if inp.pressed("LEFT"):
                    self.slot_idx = (self.slot_idx - 1) % 8
                elif inp.pressed("RIGHT"):
                    self.slot_idx = (self.slot_idx + 1) % 8

            if inp.pressed("A"):
                self.audio.stop_playback()
                if s.load_slot(self.slot_idx):
                    for i in range(NUM_INSTS):
                        self.audio.rebuild_instrument_safe(i)
                    self._refresh_slot_names()
                    s.show_toast(f"LOADED SLOT {self.slot_idx + 1:02d}")
                else:
                    s.show_toast("SLOT EMPTY")
            elif inp.pressed("X"):
                ok, _ = s.save_slot(self.slot_idx)
                self._refresh_slot_names()
                s.show_toast(f"SAVED SLOT {self.slot_idx + 1:02d}" if ok else "SAVE ERROR")
            elif inp.pressed("Y"):
                self.renaming = True
                self.rename_buf = s.project_name[:12]
                self.r_row = 0
                self.r_col = 0

        elif key == "theme":
            if not inp.is_held("SELECT"):
                if inp.pressed("LEFT"):
                    s.custom_theme = None
                    self.ui.apply_theme((s.theme_idx - 1) % len(THEMES))
                    s.save_config()
                    s.show_toast(f"THEME: {self.ui.theme_name}", 1.1)
                elif inp.pressed("RIGHT"):
                    s.custom_theme = None
                    self.ui.apply_theme((s.theme_idx + 1) % len(THEMES))
                    s.save_config()
                    s.show_toast(f"THEME: {self.ui.theme_name}", 1.1)
            if inp.pressed("A") or inp.pressed("Y"):
                self.editing_theme = True
                self.theme_row = 0
                self.theme_col = 0

        elif key == "demo" and inp.pressed("A"):
            self.audio.stop_playback()
            s.reset_project(load_demo=True)
            for i in range(NUM_INSTS):
                self.audio.rebuild_instrument_safe(i)
            s.show_toast("DEMO GROOVE LOADED")

        elif key == "reset" and inp.pressed("A"):
            if not self._confirm_reset:
                self._confirm_reset = True
                s.show_toast("PRESS A AGAIN TO RESET")
            else:
                self.audio.stop_playback()
                s.reset_project(load_demo=False)
                for i in range(NUM_INSTS):
                    self.audio.rebuild_instrument_safe(i)
                self._confirm_reset = False
                s.show_toast("PROJECT CLEARED")

        elif key == "help" and inp.pressed("A"):
            self.ui.help_page = 0
            self.ui.help_open = True

        elif key == "exit" and inp.pressed("A"):
            self._request_exit()

    def _handle_rename_modal(self, inp):
        s = self.state
        if inp.pressed("X"):
            self.renaming = False
            return
        if inp.pressed("START"):
            s.project_name = self.rename_buf.strip()[:12] or "UNTITLED"
            self.renaming = False
            s.show_toast(f"NAME: {s.project_name}")
            return
        if inp.pressed("B"):
            if self.rename_buf:
                self.rename_buf = self.rename_buf[:-1]
            else:
                self.renaming = False
            return

        if not inp.is_held("SELECT"):
            if inp.pressed("UP"):
                self.r_row = (self.r_row - 1) % 4
                if self.r_row == 3:
                    self.r_col = min(2, self.r_col)
            elif inp.pressed("DOWN"):
                self.r_row = (self.r_row + 1) % 4
                if self.r_row == 3:
                    self.r_col = min(2, self.r_col)
            elif inp.pressed("LEFT"):
                max_c = 3 if self.r_row == 3 else GRID_COLS
                self.r_col = (self.r_col - 1) % max_c
            elif inp.pressed("RIGHT"):
                max_c = 3 if self.r_row == 3 else GRID_COLS
                self.r_col = (self.r_col + 1) % max_c

        if inp.pressed("A"):
            if self.r_row < 3:
                idx = self.r_row * GRID_COLS + self.r_col
                if idx < len(NAME_CHARS) and len(self.rename_buf) < 12:
                    self.rename_buf += NAME_CHARS[idx]
            else:
                if self.r_col == 0:  # DEL
                    self.rename_buf = self.rename_buf[:-1]
                elif self.r_col == 1:  # CLR
                    self.rename_buf = ""
                else:  # OK
                    s.project_name = self.rename_buf.strip()[:12] or "UNTITLED"
                    self.renaming = False
                    s.show_toast(f"NAME: {s.project_name}")

    def draw(self, screen):
        s = self.state
        ui = self.ui
        px, py, pw, ph = 44, ROOM_Y + 10, 552, ROOM_H - 20
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.border, (px, py, pw, ph), 1)

        screen.blit(ui.f_lg.render("SYSTEM MENU", True, ui.accent), (px + 18, py + 12))
        proj_surf = ui.f_sm.render(f"PROJ: {s.project_name}", True, ui.accent2)
        screen.blit(proj_surf, (px + pw - proj_surf.get_width() - 18, py + 16))
        pygame.draw.line(screen, ui.border, (px + 14, py + 44), (px + pw - 14, py + 44))

        ry0 = py + 52
        row_h = 42
        for idx, (label, key) in enumerate(self.ITEMS):
            ry = ry0 + idx * row_h
            is_sel = (idx == self.cursor)

            if is_sel:
                pygame.draw.rect(screen, ui.cursor_bg, (px + 14, ry, pw - 28, row_h - 5))
                pygame.draw.rect(screen, ui.accent, (px + 14, ry, pw - 28, row_h - 5), 1)
            elif idx % 2 == 1:
                pygame.draw.rect(screen, ui.panel_alt, (px + 14, ry, pw - 28, row_h - 5))

            screen.blit(ui.f_md.render(label, True, ui.accent if is_sel else ui.ink), (px + 28, ry + 9))

            val_str = ""
            val_col = ui.accent2
            if key == "bpm":
                val_str = f"< {s.bpm:03d} >"
            elif key == "swing":
                val_str = f"< {s.swing:02d}% >"
            elif key == "slot":
                sname = self.slot_names[self.slot_idx]
                val_str = f"< {self.slot_idx + 1:02d}: {sname} >"
                val_col = ui.play if sname != "EMPTY" else ui.dim
            elif key == "theme":
                val_str = f"< {ui.theme_name[:12]} > [A:4-COL]"
                val_col = ui.accent
            elif key == "demo":
                val_str = "[A] LOAD"
                val_col = ui.accent
            elif key == "reset":
                val_str = "[A] CONFIRM!" if self._confirm_reset else "[A] CLEAR"
                val_col = ui.warn if self._confirm_reset else ui.dim
            elif key == "help":
                val_str = "[A / SEL+Y]"
                val_col = ui.accent2
            elif key == "exit":
                val_str = "[A] QUIT"
                val_col = ui.warn

            if val_str:
                vs = ui.f_md.render(val_str, True, val_col)
                screen.blit(vs, (px + pw - vs.get_width() - 28, ry + 9))

        if self.renaming:
            self._draw_rename_modal(screen)
        elif self.editing_theme:
            self._draw_theme_modal(screen)

    def _ensure_custom_theme(self):
        s = self.state
        if not isinstance(s.custom_theme, dict):
            c1, c2, c3, c4 = self.ui.active_4colors
            s.custom_theme = {
                "c1_track": list(c1),
                "c2_panel": list(c2),
                "c3_ink": list(c3),
                "c4_bg": list(c4),
            }
        return s.custom_theme

    def _handle_theme_modal(self, inp):
        s = self.state
        if inp.pressed("B") or inp.pressed("X") or inp.pressed("START"):
            self.editing_theme = False
            s.save_config()
            s.show_toast("THEME SAVED", 1.0)
            return

        if not inp.is_held("A"):
            if inp.pressed("L1"):
                s.custom_theme = None
                self.ui.apply_theme((s.theme_idx - 1) % len(THEMES))
                s.save_config()
                return
            if inp.pressed("R1"):
                s.custom_theme = None
                self.ui.apply_theme((s.theme_idx + 1) % len(THEMES))
                s.save_config()
                return
            if inp.pressed("Y"):
                s.custom_theme = None
                self.ui.apply_theme(s.theme_idx)
                s.save_config()
                s.show_toast("PRESET RESTORED", 0.9)
                return

        if inp.is_held("A"):
            delta = 0
            if inp.pressed("UP") or inp.pressed("RIGHT"):
                delta = 1
            elif inp.pressed("DOWN") or inp.pressed("LEFT"):
                delta = -1
            if delta != 0:
                ct = self._ensure_custom_theme()
                rkey = THEME_ROLE_KEYS[self.theme_row]
                if self.theme_col == 0:
                    swatches = THEME_SWATCHES[self.theme_row]
                    cur = tuple(ct[rkey])
                    if cur in swatches:
                        idx = (swatches.index(cur) + delta) % len(swatches)
                    else:
                        idx = 0 if delta > 0 else len(swatches) - 1
                    ct[rkey] = list(swatches[idx])
                else:
                    ch_idx = self.theme_col - 1  # 0:R, 1:G, 2:B
                    step = (25 if (inp.is_held("L1") or inp.is_held("L2")) else 5) * delta
                    ct[rkey][ch_idx] = max(0, min(255, int(ct[rkey][ch_idx]) + step))
                self.ui.apply_theme(s.theme_idx, custom_theme=ct)
                s.save_config()
            return

        if not inp.is_held("SELECT"):
            if inp.pressed("UP"):
                self.theme_row = (self.theme_row - 1) % 4
            elif inp.pressed("DOWN"):
                self.theme_row = (self.theme_row + 1) % 4
            elif inp.pressed("LEFT"):
                self.theme_col = (self.theme_col - 1) % 4
            elif inp.pressed("RIGHT"):
                self.theme_col = (self.theme_col + 1) % 4

    def _draw_theme_modal(self, screen):
        ui = self.ui
        screen.blit(ui.modal_overlay, (0, 0))
        mx, my, mw, mh = 64, 88, 512, 294
        pygame.draw.rect(screen, ui.panel, (mx, my, mw, mh))
        pygame.draw.rect(screen, ui.accent, (mx, my, mw, mh), 1)

        screen.blit(ui.f_md.render("4-COLOR THEME EDITOR", True, ui.accent), (mx + 16, my + 12))
        p_lbl = f"L1/R1: {ui.theme_name}"
        ps = ui.f_xs.render(p_lbl, True, ui.accent2)
        screen.blit(ps, (mx + mw - ps.get_width() - 16, my + 14))
        pygame.draw.line(screen, ui.border, (mx + 12, my + 36), (mx + mw - 12, my + 36))

        # Intestazione colonne
        screen.blit(ui.f_xs.render("ROLE", True, ui.dim), (mx + 22, my + 42))
        screen.blit(ui.f_xs.render("SWATCH", True, ui.dim), (mx + 230, my + 42))
        screen.blit(ui.f_xs.render("R", True, ui.dim), (mx + 318, my + 42))
        screen.blit(ui.f_xs.render("G", True, ui.dim), (mx + 382, my + 42))
        screen.blit(ui.f_xs.render("B", True, ui.dim), (mx + 446, my + 42))

        cols = self.ui.active_4colors
        ry0 = my + 60
        row_h = 40
        col_boxes = ((226, 56), (298, 56), (362, 56), (426, 56))
        for idx, label in enumerate(THEME_ROLE_LABELS):
            ry = ry0 + idx * row_h
            is_row = (idx == self.theme_row)
            pygame.draw.rect(screen, ui.panel_alt, (mx + 14, ry, mw - 28, row_h - 6))
            screen.blit(ui.f_sm.render(label, True, ui.accent if is_row else ui.ink), (mx + 22, ry + 8))

            c = cols[idx]
            for c_idx, (bx_off, bw) in enumerate(col_boxes):
                bx = mx + bx_off
                is_cell = (is_row and self.theme_col == c_idx)
                if is_cell:
                    pygame.draw.rect(screen, ui.cursor_bg, (bx, ry + 3, bw, row_h - 12))
                    pygame.draw.rect(screen, ui.accent, (bx, ry + 3, bw, row_h - 12), 1)
                if c_idx == 0:
                    pygame.draw.rect(screen, c, (bx + 10, ry + 7, bw - 20, row_h - 20))
                    pygame.draw.rect(screen, ui.border, (bx + 10, ry + 7, bw - 20, row_h - 20), 1)
                else:
                    val_s = ui.f_sm.render(f"{c[c_idx - 1]:3d}", True, ui.accent2 if is_cell else ui.ink)
                    screen.blit(val_s, (bx + 14, ry + 8))

        # Anteprima live delle 4 tonalità generate per T1..T4
        py = my + 228
        screen.blit(ui.f_xs.render("DERIVED TRACK SHADES:", True, ui.dim), (mx + 16, py))
        for t in range(4):
            tx = mx + 184 + t * 76
            tc = ui.track_colors[t]
            pygame.draw.rect(screen, ui.bg, (tx, py - 2, 66, 22))
            pygame.draw.rect(screen, tc, (tx, py - 2, 66, 22), 1)
            screen.blit(ui.f_xs.render(f"T{t + 1}", True, tc), (tx + 24, py + 2))

        screen.blit(
            ui.f_xs.render("DPAD:MOVE  A+UD:EDIT(L1:FAST)  L1/R1:PRESET  Y:RESET  B:SAVE", True, ui.dim),
            (mx + 24, my + mh - 24),
        )

    def _draw_rename_modal(self, screen):
        ui = self.ui
        screen.blit(ui.modal_overlay, (0, 0))
        mx, my, mw, mh = 110, 108, 420, 252
        pygame.draw.rect(screen, ui.panel, (mx, my, mw, mh))
        pygame.draw.rect(screen, ui.accent, (mx, my, mw, mh), 1)

        screen.blit(ui.f_md.render("RENAME PROJECT (MAX 12)", True, ui.accent), (mx + 16, my + 12))
        box_txt = f"{self.rename_buf}_" if len(self.rename_buf) < 12 else self.rename_buf
        pygame.draw.rect(screen, ui.bg, (mx + 16, my + 40, mw - 32, 30))
        pygame.draw.rect(screen, ui.accent2, (mx + 16, my + 40, mw - 32, 30), 1)
        screen.blit(ui.f_md.render(box_txt, True, ui.ink), (mx + 26, my + 46))

        gx0, gy0 = mx + 20, my + 84
        cw, ch = 29, 32
        for r in range(3):
            for c in range(GRID_COLS):
                idx = r * GRID_COLS + c
                ch_txt = NAME_CHARS[idx] if idx < len(NAME_CHARS) else " "
                disp = "SPC" if ch_txt == " " else ch_txt
                rx = gx0 + c * cw
                ry = gy0 + r * ch
                is_sel = (self.r_row == r and self.r_col == c)
                if is_sel:
                    pygame.draw.rect(screen, ui.cursor_bg, (rx, ry, cw - 2, ch - 3))
                    pygame.draw.rect(screen, ui.accent, (rx, ry, cw - 2, ch - 3), 1)
                else:
                    pygame.draw.rect(screen, ui.panel_alt, (rx, ry, cw - 2, ch - 3))
                col = ui.accent2 if is_sel else ui.ink
                ts = ui.f_xs.render(disp, True, col)
                screen.blit(ts, (rx + (cw - 2 - ts.get_width()) // 2, ry + 7))

        actions = ("DEL", "CLR", "OK")
        ay = gy0 + 3 * ch + 10
        aw = 110
        for c, act in enumerate(actions):
            ax = mx + 34 + c * 124
            is_sel = (self.r_row == 3 and self.r_col == c)
            pygame.draw.rect(screen, ui.cursor_bg if is_sel else ui.panel_alt, (ax, ay, aw, 32))
            pygame.draw.rect(screen, ui.accent if is_sel else ui.border, (ax, ay, aw, 32), 1)
            col = ui.play if act == "OK" else (ui.warn if act == "CLR" else ui.ink)
            ts = ui.f_md.render(act, True, col)
            screen.blit(ts, (ax + (aw - ts.get_width()) // 2, ay + 6))
