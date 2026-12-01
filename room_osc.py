import os
import pygame
from core_state import NUM_INSTS, OSC_WAVES, OSC_FM_RATIOS
from core_audio import SAMPLE_RATE, save_wav_mono_16bit
from ui_core import ROOM_Y, ROOM_H


class RoomOsc:
    """SX-SX: Mini-VST Oscillatore pre-renderizzato (WAVE, FM, Sub, Env, LP, Drive)."""

    LEFT_PARAMS = ("WAVE", "PULSE/SHAPE", "SUB MIX", "FM AMT", "FM RATIO")
    RIGHT_PARAMS = ("ATTACK", "DECAY", "PITCH ENV", "LP CUTOFF", "DRIVE")

    def __init__(self, state, audio, ui):
        self.state = state
        self.audio = audio
        self.ui = ui
        self.col = 0  # 0: sinistra, 1: destra
        self.row = 0  # 0..4
        self._a_used_as_mod = False

    def hint_text(self):
        return "L1/R1:INST  A+DIR:EDIT  X/R3:TEST  Y:SAVE WAV  B:RESET  SEL+R:SMP"

    def _audition_now(self):
        s = self.state
        self.audio.audition(s.active_inst, s.last_note, s.last_vol)

    def _audition_if_stopped(self):
        if not self.state.playing:
            self._audition_now()

    def _refresh_cached_wave(self, inst):
        self.audio.rebuild_instrument_safe(self.state.active_inst)

    def handle_input(self, inp):
        s = self.state
        inst = s.instruments[s.active_inst]

        if inp.pressed("A"):
            self._a_used_as_mod = False

        if not inp.is_held("A"):
            if inp.pressed("L1"):
                s.active_inst = (s.active_inst - 1) % NUM_INSTS
                self._audition_if_stopped()
                return
            if inp.pressed("R1"):
                s.active_inst = (s.active_inst + 1) % NUM_INSTS
                self._audition_if_stopped()
                return

        if inp.pressed("X") and not inp.is_held("A"):
            self._audition_now()
            return

        if inp.pressed("Y") and not inp.is_held("A"):
            self._export_wav(inst)
            return

        if inp.pressed("B") and not inp.is_held("A"):
            inst.reset_osc_params()
            if inst.source_type == "OSC:CUSTOM":
                inst.name = f"OSC:{inst.osc_params['wave'][:3]}"
                inst.sample_name = inst.name
                self._refresh_cached_wave(inst)
            s.show_toast("OSC PARAMS RESET", 1.1)
            self._audition_if_stopped()
            return

        if inp.is_held("A"):
            delta = 0
            if inp.pressed("RIGHT") or inp.pressed("UP"):
                delta = 1
            elif inp.pressed("LEFT") or inp.pressed("DOWN"):
                delta = -1

            if delta != 0:
                self._a_used_as_mod = True
                coarse = inp.is_held("L1") or inp.is_held("L2")
                self._adjust_param(inst, delta, coarse)
                inst.source_type = "OSC:CUSTOM"
                inst.name = f"OSC:{inst.osc_params['wave'][:3]}"
                inst.sample_name = inst.name
                self._refresh_cached_wave(inst)
                self._audition_if_stopped()
                return

        if inp.released("A") and not self._a_used_as_mod:
            self._audition_if_stopped()
            return

        if not inp.is_held("A") and not inp.is_held("SELECT"):
            if inp.pressed("UP"):
                self.row = (self.row - 1) % 5
            elif inp.pressed("DOWN"):
                self.row = (self.row + 1) % 5
            elif inp.pressed("LEFT") or inp.pressed("RIGHT"):
                self.col = 1 - self.col

    def _adjust_param(self, inst, delta, coarse):
        p = inst.osc_params
        if self.col == 0:
            if self.row == 0:  # WAVE
                cur = p["wave"] if p["wave"] in OSC_WAVES else OSC_WAVES[0]
                p["wave"] = OSC_WAVES[(OSC_WAVES.index(cur) + delta) % len(OSC_WAVES)]
            elif self.row == 1:  # PULSE/SHAPE
                step = 0.15 if coarse else 0.05
                p["pw"] = round(max(0.10, min(0.90, p["pw"] + delta * step)), 2)
            elif self.row == 2:  # SUB MIX
                step = 0.20 if coarse else 0.05
                p["sub_mix"] = round(max(0.0, min(1.0, p["sub_mix"] + delta * step)), 2)
            elif self.row == 3:  # FM AMT
                step = 0.20 if coarse else 0.05
                p["fm_amt"] = round(max(0.0, min(1.0, p["fm_amt"] + delta * step)), 2)
            elif self.row == 4:  # FM RATIO
                cur_r = p["fm_ratio"] if p["fm_ratio"] in OSC_FM_RATIOS else 2.0
                p["fm_ratio"] = OSC_FM_RATIOS[(OSC_FM_RATIOS.index(cur_r) + delta) % len(OSC_FM_RATIOS)]
        else:
            if self.row == 0:  # ATTACK
                step = 0.025 if coarse else 0.005
                p["attack"] = round(max(0.0, min(0.150, p["attack"] + delta * step)), 3)
            elif self.row == 1:  # DECAY
                step = 0.10 if coarse else 0.02
                inst.decay = round(max(0.08, min(0.90, inst.decay + delta * step)), 2)
            elif self.row == 2:  # PITCH ENV
                step = 12 if coarse else 1
                p["pitch_env"] = max(-24, min(24, int(p["pitch_env"]) + delta * step))
            elif self.row == 3:  # LP CUTOFF
                step = 0.20 if coarse else 0.05
                p["cutoff"] = round(max(0.05, min(1.0, p["cutoff"] + delta * step)), 2)
            elif self.row == 4:  # DRIVE
                step = 0.20 if coarse else 0.05
                p["drive"] = round(max(0.0, min(1.0, p["drive"] + delta * step)), 2)

    def _export_wav(self, inst):
        s = self.state
        idx = s.active_inst
        self._refresh_cached_wave(inst)
        with self.audio._lock:
            cached = self.audio.cached_insts[idx]
            samples = list(cached.raw_samples)
            sr = cached.source_sr

        os.makedirs(s.samples_dir, exist_ok=True)
        out_path = ""
        out_name = ""
        for nn in range(1, 100):
            fname = f"osc_I{idx + 1:02d}_{nn:02d}.wav"
            cand = os.path.join(s.samples_dir, fname)
            if not os.path.exists(cand):
                out_path = cand
                out_name = fname
                break

        if not out_path:
            s.show_toast("SAMPLES DIR FULL", 1.4)
            return

        if save_wav_mono_16bit(out_path, samples, sr):
            s.show_toast(f"SAVED {out_name}", 1.8)
        else:
            s.show_toast("WAV EXPORT ERROR", 1.4)

    def draw(self, screen):
        self._draw_oscilloscope(screen)
        self._draw_param_columns(screen)

    def _draw_oscilloscope(self, screen):
        s = self.state
        ui = self.ui
        inst = s.instruments[s.active_inst]

        px, py, pw, ph = 6, ROOM_Y + 4, 628, 128
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.border, (px, py, pw, ph), 1)

        screen.blit(ui.f_md.render("MINI-VST OSCILLATOR", True, ui.accent), (px + 12, py + 7))

        # Badge slot strumento attivo (L1 / R1)
        is_cust = (inst.source_type == "OSC:CUSTOM")
        badge_col = ui.play if is_cust else ui.accent2
        badge_txt = f"I{inst.index + 1:02d} {inst.name} [{inst.source_type}]"
        b_surf = ui.f_sm.render(badge_txt, True, badge_col)
        screen.blit(b_surf, (px + pw - b_surf.get_width() - 12, py + 8))

        # Box oscilloscopio
        vx, vy, vw, vh = px + 10, py + 32, pw - 20, 88
        pygame.draw.rect(screen, ui.bg, (vx, vy, vw, vh))
        pygame.draw.rect(screen, ui.border, (vx, vy, vw, vh), 1)
        mid_y = vy + vh // 2
        pygame.draw.line(screen, ui.panel_alt, (vx + 2, mid_y), (vx + vw - 2, mid_y), 1)

        raw = self.audio.cached_insts[s.active_inst].raw_samples
        total = len(raw)
        if total >= 2:
            win = min(420, total)
            if is_cust:
                att_idx = int(inst.osc_params.get("attack", 0.0) * SAMPLE_RATE)
                start = max(0, min(att_idx, total - win))
            else:
                start = 0

            n_pts = 150
            pts = []
            half_h = (vh // 2) - 5
            denom = float(n_pts - 1)
            span = float(win - 1)
            for k in range(n_pts):
                si = start + min(win - 1, int((k / denom) * span))
                sx = vx + 4 + int((k / denom) * (vw - 8))
                sy = mid_y - int(raw[si] * half_h)
                pts.append((sx, sy))
            pygame.draw.lines(screen, ui.accent if is_cust else ui.accent2, False, pts, 2)

    def _draw_param_columns(self, screen):
        s = self.state
        ui = self.ui
        inst = s.instruments[s.active_inst]
        p = inst.osc_params

        left_vals = (
            p["wave"],
            f"{int(round(p['pw'] * 100)):2d}%",
            f"{int(round(p['sub_mix'] * 100)):3d}%",
            f"{int(round(p['fm_amt'] * 100)):3d}%",
            f"x{p['fm_ratio']:.1f}",
        )
        right_vals = (
            f"{int(round(p['attack'] * 1000)):3d}ms",
            f"{int(round(inst.decay * 1000)):3d}ms",
            f"{int(p['pitch_env']):+03d} ST",
            f"{int(round(p['cutoff'] * 100)):3d}%",
            f"{int(round(p['drive'] * 100)):3d}%",
        )

        col_specs = (
            (0, 6, "SOURCE & TONE", self.LEFT_PARAMS, left_vals),
            (1, 323, "ENV & GRIT", self.RIGHT_PARAMS, right_vals),
        )

        py = ROOM_Y + 138
        pw = 311
        ph = ROOM_H - 144

        for c_idx, px, title, labels, vals in col_specs:
            is_col = (self.col == c_idx)
            pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
            pygame.draw.rect(screen, ui.accent if is_col else ui.border, (px, py, pw, ph), 1)

            screen.blit(ui.f_md.render(title, True, ui.accent if is_col else ui.ink), (px + 12, py + 8))
            pygame.draw.line(screen, ui.border, (px + 8, py + 31), (px + pw - 8, py + 31))

            ry0 = py + 40
            row_h = 46
            for r_idx, lbl in enumerate(labels):
                ry = ry0 + r_idx * row_h
                is_sel = (is_col and self.row == r_idx)
                bg = ui.cursor_bg if is_sel else ui.panel_alt
                pygame.draw.rect(screen, bg, (px + 10, ry, pw - 20, row_h - 6))
                if is_sel:
                    pygame.draw.rect(screen, ui.accent, (px + 10, ry, pw - 20, row_h - 6), 1)

                screen.blit(ui.f_xs.render(lbl, True, ui.accent if is_sel else ui.dim), (px + 20, ry + 13))
                vs = ui.f_md.render(vals[r_idx], True, ui.accent2 if is_sel else ui.ink)
                screen.blit(vs, (px + pw - vs.get_width() - 22, ry + 11))
