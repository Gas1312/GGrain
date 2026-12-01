import os
import re
import pygame
from core_state import NUM_TRACKS, NUM_INSTS
from ui_core import ROOM_Y, ROOM_H


class RoomMaster:
    """DOWN: Live Mixer (sinistra) + Offline Mastering, WAV & MIDI Export/Import (destra)."""

    MASTER_ROWS = (
        "SATURATOR",
        "REVERB MIX",
        "COMPRESSOR",
        "EXPORT LOOPS",
        "EXPORT WAV",
        "EXPORT MIDI",
        "IMPORT MIDI",
    )

    def __init__(self, state, audio, ui):
        self.state = state
        self.audio = audio
        self.ui = ui
        self.pane = 0  # 0: LIVE MIXER, 1: OFFLINE MASTERING & EXPORT/IMPORT
        self.mixer_col = 0  # 0..3: T1..T4, 4: MASTER
        self.master_row = 0  # 0..6
        self._a_used_as_mod = False

        self.midi_files = []  # lista di (label, full_path)
        self.midi_idx = 0
        self.import_track = 0  # traccia destinazione T1..T4
        self.refresh_midi_list()

    def refresh_midi_list(self):
        """Scansiona file .mid/.midi in projects/ e samples/."""
        found = []
        for root_dir in (self.state.projects_dir, self.state.samples_dir):
            if os.path.isdir(root_dir):
                for dirpath, _, filenames in os.walk(root_dir):
                    for fn in filenames:
                        low = fn.lower()
                        if low.endswith(".mid") or low.endswith(".midi"):
                            full = os.path.join(dirpath, fn)
                            found.append((fn, full))
        found.sort(key=lambda item: item[0].lower())
        self.midi_files = found
        if self.midi_files:
            self.midi_idx = max(0, min(len(self.midi_files) - 1, self.midi_idx))
        else:
            self.midi_idx = 0

    def hint_text(self):
        if self.pane == 0:
            return "LR:CH/EXPORT  A+UD:VOL  X:MUTE  Y:SOLO  L1/R1:PANE"
        if self.master_row == 4:
            return "A:EXPORT WAV  UD:ROW  LR/L1/R1:MIXER  SEL+UP:CENTER"
        if self.master_row == 5:
            return "A:EXPORT MIDI  UD:ROW  LR/L1/R1:MIXER"
        if self.master_row == 6:
            return "A:IMPORT(EMPTY)  A+LR:FILE  X:TRACK  B:SCAN  L1:MIXER"
        return "A+LR:ADJUST(L1:COARSE)  UD:ROW  LR/L1/R1:MIXER"

    def handle_input(self, inp):
        s = self.state

        if inp.pressed("A"):
            self._a_used_as_mod = False

        if not inp.is_held("A"):
            if inp.pressed("L1") or inp.pressed("R1"):
                self.pane = 1 - self.pane
                if self.pane == 1:
                    self.refresh_midi_list()
                return

        if self.pane == 0:
            self._handle_mixer_pane(inp, s)
        else:
            self._handle_master_pane(inp, s)

    def _handle_mixer_pane(self, inp, s):
        if inp.is_held("A") and (inp.pressed("UP") or inp.pressed("DOWN")):
            self._a_used_as_mod = True
            step = 0.15 if (inp.is_held("L1") or inp.is_held("L2")) else 0.05
            delta = step if inp.pressed("UP") else -step
            if self.mixer_col < NUM_TRACKS:
                t = self.mixer_col
                s.track_vol[t] = round(max(0.0, min(1.0, s.track_vol[t] + delta)), 2)
            else:
                s.master_vol = round(max(0.0, min(1.0, s.master_vol + delta)), 2)
            return

        if inp.pressed("X") and not inp.is_held("A"):
            if self.mixer_col < NUM_TRACKS:
                t = self.mixer_col
                s.track_muted[t] = not s.track_muted[t]
                s.show_toast(f"T{t + 1} {'MUTED' if s.track_muted[t] else 'UNMUTED'}", 1.0)
            return

        if inp.pressed("Y") and not inp.is_held("A"):
            if self.mixer_col < NUM_TRACKS:
                t = self.mixer_col
                s.track_solo[t] = not s.track_solo[t]
                s.show_toast(f"T{t + 1} {'SOLO ON' if s.track_solo[t] else 'SOLO OFF'}", 1.0)
            return

        if not inp.is_held("A") and not inp.is_held("SELECT"):
            if inp.pressed("LEFT"):
                self.mixer_col = max(0, self.mixer_col - 1)
            elif inp.pressed("RIGHT"):
                if self.mixer_col < NUM_TRACKS:
                    self.mixer_col += 1
                else:
                    self.pane = 1
                    self.refresh_midi_list()

    def _handle_master_pane(self, inp, s):
        if inp.is_held("A"):
            if self.master_row < 4:
                delta = 0
                if inp.pressed("RIGHT") or inp.pressed("UP"):
                    delta = 1
                elif inp.pressed("LEFT") or inp.pressed("DOWN"):
                    delta = -1
                if delta != 0:
                    self._a_used_as_mod = True
                    coarse = inp.is_held("L1") or inp.is_held("L2")
                    self._adjust_master_fx(s, delta, coarse)
                    return
            elif self.master_row == 6 and (inp.pressed("LEFT") or inp.pressed("RIGHT")):
                self._a_used_as_mod = True
                if self.midi_files:
                    delta = 1 if inp.pressed("RIGHT") else -1
                    self.midi_idx = (self.midi_idx + delta) % len(self.midi_files)
                return

        if inp.released("A") and not self._a_used_as_mod:
            if self.master_row == 4:
                self._run_export_wav(s)
            elif self.master_row == 5:
                self._run_export_midi(s)
            elif self.master_row == 6:
                self._run_import_midi(s)
            return

        if self.master_row == 6 and not inp.is_held("A"):
            if inp.pressed("X"):
                self.import_track = (self.import_track + 1) % NUM_TRACKS
                s.show_toast(f"MIDI TARGET: T{self.import_track + 1}", 0.9)
                return
            if inp.pressed("B"):
                self.refresh_midi_list()
                s.show_toast(f"FOUND {len(self.midi_files)} MID", 1.0)
                return

        if not inp.is_held("A") and not inp.is_held("SELECT"):
            if inp.pressed("UP"):
                self.master_row = (self.master_row - 1) % len(self.MASTER_ROWS)
            elif inp.pressed("DOWN"):
                self.master_row = (self.master_row + 1) % len(self.MASTER_ROWS)
            elif inp.pressed("LEFT") or inp.pressed("RIGHT"):
                self.pane = 0

    def _adjust_master_fx(self, s, delta, coarse):
        mfx = s.master_fx
        step = 0.15 if coarse else 0.05
        if self.master_row == 0:
            mfx["sat_drive"] = round(max(0.0, min(1.0, mfx["sat_drive"] + delta * step)), 2)
        elif self.master_row == 1:
            mfx["reverb_mix"] = round(max(0.0, min(1.0, mfx["reverb_mix"] + delta * step)), 2)
        elif self.master_row == 2:
            mfx["comp_amt"] = round(max(0.0, min(1.0, mfx["comp_amt"] + delta * step)), 2)
        elif self.master_row == 3:
            mfx["export_loops"] = max(1, min(4, int(mfx["export_loops"]) + delta))

    def _next_export_path(self, s, ext):
        safe_name = re.sub(r"[^A-Za-z0-9_-]", "_", (s.project_name or "UNTITLED")).strip("_") or "GRAIN"
        os.makedirs(s.projects_dir, exist_ok=True)
        for nn in range(1, 100):
            fname = f"{safe_name}_{nn:02d}.{ext}"
            cand = os.path.join(s.projects_dir, fname)
            if not os.path.exists(cand):
                return cand, fname
        return "", ""

    def _run_export_wav(self, s):
        self.audio.stop_playback()
        out_path, out_name = self._next_export_path(s, "wav")
        if not out_path:
            s.show_toast("EXPORT DIR FULL", 1.5)
            return
        ok = self.audio.export_song_wav(out_path, loops=s.master_fx["export_loops"])
        s.show_toast(f"EXPORTED {out_name}" if ok else "EMPTY SONG - NO EXPORT", 2.0)

    def _run_export_midi(self, s):
        self.audio.stop_playback()
        out_path, out_name = self._next_export_path(s, "mid")
        if not out_path:
            s.show_toast("EXPORT DIR FULL", 1.5)
            return
        ok = self.audio.export_song_midi(out_path, loops=s.master_fx["export_loops"])
        if ok:
            self.refresh_midi_list()
            s.show_toast(f"MIDI: {out_name}", 2.0)
        else:
            s.show_toast("EMPTY SONG - NO MIDI", 1.6)

    def _run_import_midi(self, s):
        self.audio.stop_playback()
        if not self.midi_files:
            s.show_toast("NO .MID IN projects/", 1.4)
            return
        _, midi_path = self.midi_files[self.midi_idx]
        ok, msg = s.import_midi_to_state(midi_path, target_track=self.import_track)
        if ok:
            for i in range(NUM_INSTS):
                self.audio.rebuild_instrument_safe(i)
        s.show_toast(msg, 2.0)

    def draw(self, screen):
        self._draw_mixer_pane(screen)
        self._draw_master_pane(screen)

    def _draw_mixer_pane(self, screen):
        s = self.state
        ui = self.ui
        is_focus = (self.pane == 0)

        px, py, pw, ph = 6, ROOM_Y + 4, 316, ROOM_H - 8
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.accent if is_focus else ui.border, (px, py, pw, ph), 1)

        screen.blit(ui.f_md.render("LIVE MIXER", True, ui.accent if is_focus else ui.ink), (px + 12, py + 8))
        pygame.draw.line(screen, ui.border, (px + 8, py + 32), (px + pw - 8, py + 32))

        strip_w = 55
        gap = 6
        x0 = px + 10
        rail_y = py + 46
        rail_h = 250

        for idx in range(NUM_TRACKS + 1):
            sx = x0 + idx * (strip_w + gap)
            is_sel = (is_focus and self.mixer_col == idx)
            is_mst = (idx == NUM_TRACKS)
            col = ui.accent2 if is_mst else ui.track_colors[idx]

            pygame.draw.rect(screen, ui.cursor_bg if is_sel else ui.panel_alt, (sx, rail_y - 4, strip_w, ph - 52))
            if is_sel:
                pygame.draw.rect(screen, ui.accent, (sx, rail_y - 4, strip_w, ph - 52), 1)

            lbl = "MST" if is_mst else f"T{idx + 1}"
            screen.blit(ui.f_sm.render(lbl, True, col), (sx + 15, rail_y + 2))

            vol = s.master_vol if is_mst else s.track_vol[idx]
            vu = s.master_vu if is_mst else s.live_vu[idx]

            fx, fy, fw, fh = sx + 10, rail_y + 26, 16, rail_h - 36
            pygame.draw.rect(screen, ui.bg, (fx, fy, fw, fh))
            fill_h = int(max(0.0, min(1.0, vol)) * (fh - 4))
            if fill_h > 0:
                pygame.draw.rect(screen, col, (fx + 2, fy + fh - 2 - fill_h, fw - 4, fill_h))
            knob_y = fy + fh - 4 - fill_h
            pygame.draw.rect(screen, ui.ink, (fx - 2, knob_y, fw + 4, 5))

            vx, vy, vw, vh = sx + 34, fy, 10, fh
            pygame.draw.rect(screen, ui.bg, (vx, vy, vw, vh))
            v_h = int(max(0.0, min(1.0, vu)) * (vh - 2))
            if v_h > 0:
                v_col = ui.warn if vu > 0.88 else ui.play
                pygame.draw.rect(screen, v_col, (vx + 1, vy + vh - 1 - v_h, vw - 2, v_h))

            pct_str = f"{int(round(vol * 100)):3d}"
            screen.blit(ui.f_xs.render(pct_str, True, ui.ink), (sx + 15, rail_y + rail_h - 2))

            if not is_mst:
                m_col = ui.warn if s.track_muted[idx] else ui.dim
                s_col = ui.accent2 if s.track_solo[idx] else ui.dim
                screen.blit(ui.f_xs.render("M", True, m_col), (sx + 12, rail_y + rail_h + 20))
                screen.blit(ui.f_xs.render("S", True, s_col), (sx + 34, rail_y + rail_h + 20))

    def _draw_master_pane(self, screen):
        s = self.state
        ui = self.ui
        is_focus = (self.pane == 1)

        px, py, pw, ph = 328, ROOM_Y + 4, 306, ROOM_H - 8
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.accent if is_focus else ui.border, (px, py, pw, ph), 1)

        screen.blit(ui.f_md.render("MASTERING & MIDI", True, ui.accent if is_focus else ui.ink), (px + 12, py + 8))
        pygame.draw.line(screen, ui.border, (px + 8, py + 32), (px + pw - 8, py + 32))

        mfx = s.master_fx
        if self.master_row == 6 and not s.is_song_empty():
            imp_str = "RESET FIRST"
        elif self.midi_files:
            m_name = os.path.splitext(self.midi_files[self.midi_idx][0])[0][:10]
            imp_str = f"{m_name}>T{self.import_track + 1}"
        else:
            imp_str = f"NONE>T{self.import_track + 1}"

        vals = (
            f"{int(round(mfx['sat_drive'] * 100)):3d}%",
            f"{int(round(mfx['reverb_mix'] * 100)):3d}%",
            f"{int(round(mfx['comp_amt'] * 100)):3d}%",
            f"{int(mfx['export_loops'])}x",
            "WAV >",
            "MID >",
            imp_str,
        )

        ry0 = py + 42
        row_h = 46
        for idx, label in enumerate(self.MASTER_ROWS):
            ry = ry0 + idx * row_h
            is_sel = (is_focus and self.master_row == idx)
            is_action = (idx >= 4)

            if is_sel:
                bg = ui.cursor_bg
                bcol = ui.play if idx in (4, 5) else ui.accent
            else:
                bg = (22, 40, 28) if idx == 4 else ui.panel_alt
                bcol = ui.play if idx == 4 else ui.border

            pygame.draw.rect(screen, bg, (px + 10, ry, pw - 20, row_h - 6))
            pygame.draw.rect(screen, bcol, (px + 10, ry, pw - 20, row_h - 6), 1)

            l_col = ui.play if idx == 4 else (ui.accent if is_sel else ui.ink)
            screen.blit(ui.f_sm.render(label, True, l_col), (px + 18, ry + 11))

            if idx == 6 and not s.is_song_empty():
                v_col = ui.warn
            elif idx in (4, 5):
                v_col = ui.play if idx == 4 else ui.accent2
            else:
                v_col = ui.accent2 if is_sel else ui.ink
            vs = ui.f_sm.render(vals[idx], True, v_col)
            screen.blit(vs, (px + pw - vs.get_width() - 18, ry + 11))

        foot = (
            "RESET SONG BEFORE MIDI IMPORT"
            if (self.master_row == 6 and not s.is_song_empty())
            else f"OUT: projects/{s.project_name[:10]}_NN"
        )
        foot_col = ui.warn if (self.master_row == 6 and not s.is_song_empty()) else ui.dim
        screen.blit(ui.f_xs.render(foot, True, foot_col), (px + 12, py + ph - 24))
