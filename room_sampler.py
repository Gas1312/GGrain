import os
import pygame
from core_state import NUM_INSTS
from core_audio import (
    load_wav_ableton_safe, auto_trim_samples, normalize_samples
)
from ui_core import ROOM_Y, ROOM_H


class RoomSampler:
    """SX: Campionatore USB Mic, Trim Start/End, Auto-Trim/Normalize e Browser WAV."""

    VISIBLE_FILES = 12

    def __init__(self, state, audio, ui, hw=None):
        self.state = state
        self.audio = audio
        self.ui = ui
        self.hw = hw

        self.pane = 0  # 0: WAVEFORM/TRIM/REC, 1: WAV BROWSER
        self.trim_row = 0  # 0: START, 1: END, 2: NORMALIZE VOL, 3: AUTO-TRIM
        self.wav_files = []  # lista di (rel_label, full_path)
        self.browser_idx = 0
        self.scroll_idx = 0
        self._a_used_as_mod = False

        self.refresh_wav_list()

    def hint_text(self):
        if self.pane == 0:
            if self.trim_row >= 2:
                return "A:RUN ACTION  UD:ROW  X:MIC REC  Y:TRIM+NORM  LR:BROWSER"
            return "L1/R1:INST  A+LR:TRIM  X:MIC REC  Y:TRIM+NORM  LR:BROWSER"
        return "L1/R1:INST  UD:SELECT  A:LOAD WAV  B:REFRESH  X:MIC REC  LR:TRIM"

    def refresh_wav_list(self):
        """Scansiona ricorsivamente samples/ e samples/mic/ per file .wav."""
        root = self.state.samples_dir
        found = []
        if os.path.isdir(root):
            for dirpath, _, filenames in os.walk(root):
                for fn in filenames:
                    if fn.lower().endswith(".wav"):
                        full = os.path.join(dirpath, fn)
                        rel = os.path.relpath(full, root).replace("\\", "/")
                        found.append((rel, full))
        found.sort(key=lambda item: item[0].lower())
        self.wav_files = found
        if self.wav_files:
            self.browser_idx = max(0, min(len(self.wav_files) - 1, self.browser_idx))
        else:
            self.browser_idx = 0
        self._sync_browser_scroll()

    def _sync_browser_scroll(self):
        if self.browser_idx < self.scroll_idx:
            self.scroll_idx = self.browser_idx
        elif self.browser_idx >= self.scroll_idx + self.VISIBLE_FILES:
            self.scroll_idx = self.browser_idx - self.VISIBLE_FILES + 1

    def _audition_now(self):
        s = self.state
        self.audio.audition(s.active_inst, s.last_note, s.last_vol)

    def _audition_if_stopped(self):
        if not self.state.playing:
            self._audition_now()

    def _load_wav_into_active(self, full_path, announce=True):
        s = self.state
        inst = s.instruments[s.active_inst]
        base = os.path.splitext(os.path.basename(full_path))[0]
        inst.source_type = "WAV"
        inst.sample_path = full_path
        inst.sample_name = base[:14]
        inst.name = base[:8]
        inst.start_pos = 0.0
        inst.end_pos = 1.0
        self.audio.rebuild_instrument_safe(s.active_inst)
        if announce:
            s.show_toast(f"LOADED {inst.name}", 1.3)
        self._audition_if_stopped()

    def _poll_recorded_wav(self):
        if self.hw is not None and self.hw.last_recorded_wav:
            rec_path = self.hw.last_recorded_wav
            self.hw.last_recorded_wav = None
            self.refresh_wav_list()
            self._load_wav_into_active(rec_path, announce=False)
            for idx, (_, fp) in enumerate(self.wav_files):
                if fp == rec_path:
                    self.browser_idx = idx
                    self._sync_browser_scroll()
                    break
            self.state.show_toast("REC LOADED!", 1.6)

    def _toggle_mic_rec(self):
        s = self.state
        if not s.mic_connected:
            s.show_toast("NO USB MIC", 1.4)
            return
        if not s.mic_recording:
            if self.hw is not None:
                self.hw.last_recorded_wav = None
            s.mic_recording = True
            s.show_toast("REC STARTED (X TO STOP)", 1.8)
        else:
            s.mic_recording = False
            s.show_toast("FINALIZING REC...", 1.2)

    def _get_active_sample_buffer(self):
        """Recupera il buffer float corrente e il suo sample rate."""
        s = self.state
        idx = s.active_inst
        inst = s.instruments[idx]
        if inst.source_type == "WAV" and inst.sample_path and os.path.exists(inst.sample_path):
            loaded, sr = load_wav_ableton_safe(inst.sample_path)
            if not loaded:
                return None, 0
            total = len(loaded)
            i0 = int(max(0.0, min(0.95, inst.start_pos)) * total)
            i1 = int(max(inst.start_pos + 0.02, min(1.0, inst.end_pos)) * total)
            buf = loaded[i0:i1] if i1 > i0 else loaded
            return buf, sr
        with self.audio._lock:
            return list(self.audio.cached_insts[idx].raw_samples), self.audio.cached_insts[idx].source_sr

    def _apply_normalize_only(self):
        s = self.state
        idx = s.active_inst
        inst = s.instruments[idx]
        with self.audio._lock:
            buf = list(self.audio.cached_insts[idx].raw_samples)
            sr = self.audio.cached_insts[idx].source_sr
        normed = normalize_samples(buf, target_peak=0.95)
        if not normed:
            s.show_toast("EMPTY SAMPLE", 1.2)
            return
        inst.start_pos = 0.0
        inst.end_pos = 1.0
        self.audio.apply_buffer_to_instrument(idx, normed, sr)
        s.show_toast("NORMALIZED 95%", 1.3)
        self._audition_if_stopped()

    def _apply_auto_trim_only(self):
        s = self.state
        idx = s.active_inst
        inst = s.instruments[idx]
        buf, sr = self._get_active_sample_buffer()
        if not buf:
            s.show_toast("EMPTY SAMPLE", 1.2)
            return
        trimmed = auto_trim_samples(buf)
        if not trimmed:
            s.show_toast("EMPTY SAMPLE", 1.2)
            return
        inst.start_pos = 0.0
        inst.end_pos = 1.0
        self.audio.apply_buffer_to_instrument(idx, trimmed, sr)
        s.show_toast("AUTO-TRIM OK", 1.3)
        self._audition_if_stopped()

    def _apply_auto_trim_normalize(self):
        s = self.state
        idx = s.active_inst
        inst = s.instruments[idx]
        buf, sr = self._get_active_sample_buffer()
        if not buf:
            s.show_toast("EMPTY SAMPLE", 1.2)
            return

        trimmed = auto_trim_samples(buf)
        normed = normalize_samples(trimmed)
        if not normed:
            s.show_toast("EMPTY SAMPLE", 1.2)
            return

        inst.start_pos = 0.0
        inst.end_pos = 1.0
        self.audio.apply_buffer_to_instrument(idx, normed, sr)
        s.show_toast("AUTO-TRIM + NORM OK", 1.3)
        self._audition_if_stopped()

    def handle_input(self, inp):
        self._poll_recorded_wav()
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
            self._toggle_mic_rec()
            return

        if inp.pressed("Y") and not inp.is_held("A"):
            self._apply_auto_trim_normalize()
            return

        if self.pane == 0:
            self._handle_trim_pane(inp, inst)
        else:
            self._handle_browser_pane(inp)

    def _handle_trim_pane(self, inp, inst):
        if inp.is_held("A") and self.trim_row in (0, 1) and (inp.pressed("LEFT") or inp.pressed("RIGHT")):
            self._a_used_as_mod = True
            step = 0.05 if (inp.is_held("L1") or inp.is_held("L2")) else 0.01
            delta = step if inp.pressed("RIGHT") else -step
            if self.trim_row == 0:
                inst.start_pos = round(max(0.0, min(inst.end_pos - 0.02, inst.start_pos + delta)), 2)
            else:
                inst.end_pos = round(max(inst.start_pos + 0.02, min(1.0, inst.end_pos + delta)), 2)
            self.audio.rebuild_instrument_safe(self.state.active_inst)
            self._audition_if_stopped()
            return

        if inp.released("A") and not self._a_used_as_mod:
            if self.trim_row == 2:
                self._apply_normalize_only()
            elif self.trim_row == 3:
                self._apply_auto_trim_only()
            else:
                self._audition_now()
            return

        if inp.pressed("B") and not inp.is_held("A"):
            inst.start_pos = 0.0
            inst.end_pos = 1.0
            self.audio.rebuild_instrument_safe(self.state.active_inst)
            self.state.show_toast("TRIM RESET", 1.0)
            self._audition_if_stopped()
            return

        if not inp.is_held("A") and not inp.is_held("SELECT"):
            if inp.pressed("UP"):
                self.trim_row = (self.trim_row - 1) % 4
            elif inp.pressed("DOWN"):
                self.trim_row = (self.trim_row + 1) % 4
            elif inp.pressed("LEFT") or inp.pressed("RIGHT"):
                self.pane = 1

    def _handle_browser_pane(self, inp):
        if inp.released("A") and not self._a_used_as_mod:
            if self.wav_files:
                _, full_path = self.wav_files[self.browser_idx]
                self._load_wav_into_active(full_path, announce=True)
            else:
                self.state.show_toast("NO WAV FILES", 1.1)
            return

        if inp.pressed("B") and not inp.is_held("A"):
            self.refresh_wav_list()
            self.state.show_toast(f"FOUND {len(self.wav_files)} WAV", 1.1)
            return

        if not inp.is_held("A") and not inp.is_held("SELECT"):
            if inp.pressed("UP") and self.wav_files:
                self.browser_idx = (self.browser_idx - 1) % len(self.wav_files)
                self._sync_browser_scroll()
            elif inp.pressed("DOWN") and self.wav_files:
                self.browser_idx = (self.browser_idx + 1) % len(self.wav_files)
                self._sync_browser_scroll()
            elif inp.pressed("LEFT") or inp.pressed("RIGHT"):
                self.pane = 0

    def draw(self, screen):
        self._poll_recorded_wav()
        self._draw_slot_bar(screen)
        self._draw_trim_mic_pane(screen)
        self._draw_browser_pane(screen)

    def _draw_slot_bar(self, screen):
        s = self.state
        ui = self.ui
        px, py, pw, ph = 6, ROOM_Y + 4, 628, 48
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.border, (px, py, pw, ph), 1)

        slot_w = 74
        gap = 3
        x0 = px + 8
        for i in range(NUM_INSTS):
            bx = x0 + i * (slot_w + gap)
            by = py + 6
            inst = s.instruments[i]
            is_act = (i == s.active_inst)
            is_wav = (inst.source_type == "WAV")
            pygame.draw.rect(screen, ui.cursor_bg if is_act else ui.panel_alt, (bx, by, slot_w, 36))
            pygame.draw.rect(screen, ui.accent if is_act else ui.border, (bx, by, slot_w, 36), 1)
            screen.blit(ui.f_xs.render(f"I{i + 1:02d}", True, ui.accent if is_act else ui.dim), (bx + 5, by + 3))
            if is_wav:
                pygame.draw.circle(screen, ui.play, (bx + slot_w - 8, by + 8), 3)
            screen.blit(ui.f_xs.render(inst.name[:8], True, ui.ink if is_act else ui.dim), (bx + 5, by + 18))

    def _draw_trim_mic_pane(self, screen):
        s = self.state
        ui = self.ui
        inst = s.instruments[s.active_inst]
        is_focus = (self.pane == 0)

        px, py, pw, ph = 6, ROOM_Y + 58, 346, ROOM_H - 64
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.accent if is_focus else ui.border, (px, py, pw, ph), 1)

        hdr = f"SAMPLER  I{inst.index + 1:02d} [{inst.source_type}]"
        screen.blit(ui.f_sm.render(hdr[:32], True, ui.accent if is_focus else ui.ink), (px + 10, py + 8))

        # Box waveform (~150 colonne min/max) + cursori START/END
        vx, vy, vw, vh = px + 10, py + 30, pw - 20, 108
        pygame.draw.rect(screen, ui.bg, (vx, vy, vw, vh))
        pygame.draw.rect(screen, ui.border, (vx, vy, vw, vh), 1)
        mid_y = vy + vh // 2
        pygame.draw.line(screen, ui.panel_alt, (vx + 2, mid_y), (vx + vw - 2, mid_y), 1)

        raw = self.audio.cached_insts[s.active_inst].raw_samples
        total = len(raw)
        if total >= 2:
            bins = 150
            half_h = (vh // 2) - 6
            step_x = (vw - 8) / float(bins)
            for b in range(bins):
                i0 = int((b / float(bins)) * total)
                i1 = max(i0 + 1, int(((b + 1) / float(bins)) * total))
                stride = max(1, (i1 - i0) // 6)
                lo = 0.0
                hi = 0.0
                for k in range(i0, min(total, i1), stride):
                    v = raw[k]
                    if v < lo:
                        lo = v
                    if v > hi:
                        hi = v
                bx = vx + 4 + int(b * step_x)
                y_top = mid_y - int(hi * half_h)
                y_bot = mid_y - int(lo * half_h)
                pygame.draw.line(screen, ui.accent if inst.source_type == "WAV" else ui.accent2, (bx, y_top), (bx, y_bot), 1)

        sx = vx + 4 + int(inst.start_pos * (vw - 8))
        ex = vx + 4 + int(inst.end_pos * (vw - 8))
        pygame.draw.line(screen, ui.play, (sx, vy + 2), (sx, vy + vh - 2), 2)
        pygame.draw.line(screen, ui.accent2, (ex, vy + 2), (ex, vy + vh - 2), 2)

        # Opzioni Trim + Normalizza Volume
        trim_y = vy + vh + 6
        trim_items = (
            ("START", f"{int(round(inst.start_pos * 100)):3d}%", ui.play),
            ("END", f"{int(round(inst.end_pos * 100)):3d}%", ui.accent2),
            ("NORMALIZE VOL", "[A] 95%", ui.accent),
            ("AUTO-TRIM", "[A] SILENCE", ui.ink),
        )
        for r_idx, (lbl, val_txt, col) in enumerate(trim_items):
            ry = trim_y + r_idx * 28
            is_sel = (is_focus and self.trim_row == r_idx)
            pygame.draw.rect(screen, ui.cursor_bg if is_sel else ui.panel_alt, (px + 10, ry, pw - 20, 25))
            if is_sel:
                pygame.draw.rect(screen, ui.accent, (px + 10, ry, pw - 20, 25), 1)
            screen.blit(ui.f_xs.render(lbl, True, col), (px + 18, ry + 6))
            vs = ui.f_sm.render(val_txt, True, ui.accent2 if is_sel else ui.ink)
            screen.blit(vs, (px + pw - vs.get_width() - 20, ry + 5))

        # Box stato USB Mic + Live Input VU-Meter
        my = trim_y + 116
        mh = ph - (my - py) - 8
        pygame.draw.rect(screen, ui.bg, (px + 10, my, pw - 20, mh))
        pygame.draw.rect(screen, ui.warn if s.mic_recording else ui.border, (px + 10, my, pw - 20, mh), 1)

        if s.mic_recording:
            m_lbl = f"[REC] {s.mic_name[:19]}"
            m_col = ui.warn
        elif s.mic_connected:
            m_lbl = f"MIC: {s.mic_name[:22]}"
            m_col = ui.play
        else:
            m_lbl = f"MIC: {s.mic_name[:22]}"
            m_col = ui.dim
        screen.blit(ui.f_xs.render(m_lbl, True, m_col), (px + 18, my + 7))

        vu_x, vu_y, vu_w, vu_h = px + 18, my + 26, pw - 36, 11
        pygame.draw.rect(screen, ui.panel_alt, (vu_x, vu_y, vu_w, vu_h))
        pygame.draw.rect(screen, ui.border, (vu_x, vu_y, vu_w, vu_h), 1)
        fw = int(max(0.0, min(1.0, s.mic_level)) * (vu_w - 2))
        if fw > 0:
            pygame.draw.rect(screen, ui.warn if s.mic_recording else ui.play, (vu_x + 1, vu_y + 1, fw, vu_h - 2))

        dur_ms = int((total / float(max(1, self.audio.cached_insts[s.active_inst].source_sr))) * 1000)
        info = f"LEN: {dur_ms}ms  ({total} smps)"
        screen.blit(ui.f_xs.render(info, True, ui.dim), (px + 18, my + 44))

    def _draw_browser_pane(self, screen):
        ui = self.ui
        is_focus = (self.pane == 1)

        px, py, pw, ph = 358, ROOM_Y + 58, 276, ROOM_H - 64
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.accent if is_focus else ui.border, (px, py, pw, ph), 1)

        screen.blit(ui.f_md.render("WAV BROWSER", True, ui.accent if is_focus else ui.ink), (px + 10, py + 7))
        cnt = ui.f_xs.render(f"{len(self.wav_files)} FILES", True, ui.dim)
        screen.blit(cnt, (px + pw - cnt.get_width() - 10, py + 10))
        pygame.draw.line(screen, ui.border, (px + 8, py + 31), (px + pw - 8, py + 31))

        if not self.wav_files:
            msg = ui.f_xs.render("NO .WAV IN samples/", True, ui.dim)
            screen.blit(msg, (px + (pw - msg.get_width()) // 2, py + 160))
            return

        ry0 = py + 38
        row_h = 26
        for vis in range(self.VISIBLE_FILES):
            idx = self.scroll_idx + vis
            if idx >= len(self.wav_files):
                break
            ry = ry0 + vis * row_h
            rel_name, _ = self.wav_files[idx]
            is_sel = (idx == self.browser_idx)

            if is_sel and is_focus:
                pygame.draw.rect(screen, ui.cursor_bg, (px + 8, ry, pw - 16, row_h - 2))
                pygame.draw.rect(screen, ui.accent, (px + 8, ry, pw - 16, row_h - 2), 1)
            elif is_sel:
                pygame.draw.rect(screen, ui.panel_alt, (px + 8, ry, pw - 16, row_h - 2))

            lbl = rel_name if len(rel_name) <= 30 else "..." + rel_name[-27:]
            col = ui.accent2 if is_sel else ui.ink
            screen.blit(ui.f_xs.render(lbl, True, col), (px + 14, ry + 6))
