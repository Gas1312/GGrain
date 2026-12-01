import os
import pygame
from core_state import NUM_INSTS, SOURCE_PRESETS, INST_FX_CMDS, midi_to_str
from ui_core import ROOM_Y, ROOM_H

FX_DEFAULT_VALS = {
    "ARP": 0x37,
    "VIB": 0x45,
    "BND": 0x20,
    "PIT": 0x02,
    "CUT": 0x03,
    "RET": 0x02,
    "DLY": 0x03,
}

FX_DESCRIPTIONS = {
    "---": "EMPTY TILE (NO EFFECT)",
    "ARP": "XY: ARPEGGIO +X, +Y SEMITONES",
    "VIB": "XY: PRE-BAKED LFO VIBRATO (SPD/DEP)",
    "BND": "XY: PRE-BAKED PITCH BEND (01-7F UP, 80-FF DN)",
    "PIT": "XY: SUB-TICK PITCH SLIDE (01-7F UP, 80-FF DN)",
    "CUT": "0X: NOTE CUT AT TICK X (1..5)",
    "RET": "0X: RETRIGGER EVERY X TICKS (1..3)",
    "DLY": "0X: DELAY NOTE TRIGGER TO TICK X (1..5)",
}


class RoomInst:
    """DX-DX: Instrument Studio & Tasselli FX stile LSDJ."""

    BASE_PARAMS = ("SOURCE", "VOLUME", "DECAY", "PITCH", "ROOT NOTE")

    def __init__(self, state, audio, ui):
        self.state = state
        self.audio = audio
        self.ui = ui
        self.pane = 0  # 0: BASE PARAMS, 1: LSDJ FX TILES
        self.param_row = 0
        self.fx_row = 0
        self._a_used_as_mod = False
        self.wav_files = []
        self._last_osc_by_inst = [
            inst.source_type if inst.source_type != "WAV" else "OSC:CUSTOM"
            for inst in state.instruments
        ]
        self._refresh_wav_files()

    def hint_text(self):
        if self.pane == 0:
            if self.param_row == 0:
                return "L1/R1:INST  A:OSC/SMP  A+LR:SRC  B:SCAN  X:TEST  LR:TILES"
            return "L1/R1:INST  LR/Y:TILES  A+DIR:EDIT  X/R3:TEST  SEL+L:TRK"
        return "L1/R1:INST  A:ON/OFF  A+UD:CMD  A+LR:VAL(L1:+-16)  B:CLR  X:TEST"

    def _refresh_wav_files(self):
        files = []
        root = getattr(self.state, "samples_dir", "")
        if root and os.path.isdir(root):
            for dirpath, _, filenames in os.walk(root):
                for fn in filenames:
                    if fn.lower().endswith(".wav"):
                        files.append(os.path.join(dirpath, fn))
        files.sort(key=lambda p: p.lower())
        self.wav_files = files

    def _apply_wav_to_inst(self, inst, full_path):
        inst.source_type = "WAV"
        inst.sample_path = full_path
        inst.sample_name = os.path.splitext(os.path.basename(full_path))[0]
        inst.name = inst.sample_name[:12]
        inst.start_pos = 0.0
        inst.end_pos = 1.0
        inst.dirty = True
        self.audio.rebuild_instrument_safe(self.state.active_inst)

    def _toggle_source_mode(self, inst):
        idx = self.state.active_inst
        if inst.source_type == "WAV":
            src = self._last_osc_by_inst[idx]
            if src not in SOURCE_PRESETS:
                src = "OSC:CUSTOM"
            inst.source_type = src
            if src == "OSC:CUSTOM":
                inst.name = f"OSC:{inst.osc_params['wave'][:3]}"
            else:
                inst.name = src.split(":")[-1]
            inst.sample_name = inst.name
            inst.dirty = True
            self.audio.rebuild_instrument_safe(idx)
            self.state.show_toast(f"SOURCE -> {src}", 1.2)
            return True

        self._refresh_wav_files()
        if not self.wav_files:
            self.state.show_toast("NO WAV IN samples/", 1.4)
            return False

        self._last_osc_by_inst[idx] = inst.source_type
        target = inst.sample_path if inst.sample_path in self.wav_files else self.wav_files[0]
        self._apply_wav_to_inst(inst, target)
        self.state.show_toast(f"SMP -> {inst.sample_name[:12]}", 1.2)
        return True

    def _audition_now(self):
        s = self.state
        self.audio.audition(s.active_inst, s.last_note, s.last_vol)

    def _audition_if_stopped(self):
        if not self.state.playing:
            self._audition_now()

    def handle_input(self, inp):
        s = self.state
        inst = s.instruments[s.active_inst]

        if inp.pressed("A"):
            self._a_used_as_mod = False

        # Cambio strumento ovunque nella stanza con L1 / R1 (quando A non è premuto)
        if not inp.is_held("A"):
            if inp.pressed("L1"):
                s.active_inst = (s.active_inst - 1) % NUM_INSTS
                self._audition_if_stopped()
                return
            if inp.pressed("R1"):
                s.active_inst = (s.active_inst + 1) % NUM_INSTS
                self._audition_if_stopped()
                return

        # Audition immediata con X
        if inp.pressed("X") and not inp.is_held("A"):
            self._audition_now()
            return

        # Switch rapido tra pannelli con Y
        if inp.pressed("Y") and not inp.is_held("A"):
            self.pane = 1 - self.pane
            return

        if self.pane == 0:
            self._handle_base_params(inp, inst)
        else:
            self._handle_fx_tiles(inp, inst)

    def _handle_base_params(self, inp, inst):
        if inp.is_held("A"):
            delta = 0
            if inp.pressed("RIGHT") or inp.pressed("UP"):
                delta = 1
            elif inp.pressed("LEFT") or inp.pressed("DOWN"):
                delta = -1

            if delta != 0:
                self._a_used_as_mod = True
                coarse = inp.is_held("L1") or inp.is_held("L2")
                self._adjust_base_param(inst, delta, coarse)
                self._audition_if_stopped()
                return

        if inp.released("A") and not self._a_used_as_mod:
            if self.param_row == 0:
                if self._toggle_source_mode(inst):
                    self._audition_if_stopped()
            else:
                self._audition_if_stopped()
            return

        if not inp.is_held("A") and not inp.is_held("SELECT"):
            if self.param_row == 0 and inp.pressed("B"):
                self._refresh_wav_files()
                self.state.show_toast(f"FOUND {len(self.wav_files)} WAV", 1.2)
            elif inp.pressed("UP"):
                self.param_row = (self.param_row - 1) % len(self.BASE_PARAMS)
            elif inp.pressed("DOWN"):
                self.param_row = (self.param_row + 1) % len(self.BASE_PARAMS)
            elif inp.pressed("RIGHT") or inp.pressed("LEFT"):
                self.pane = 1

    def _adjust_base_param(self, inst, delta, coarse):
        if self.param_row == 0:  # SOURCE (OSC <-> SMP)
            if inst.source_type == "WAV":
                if not self.wav_files:
                    self._refresh_wav_files()
                if not self.wav_files:
                    self.state.show_toast("NO WAV IN samples/", 1.4)
                    return
                step = (5 if coarse else 1) * (1 if delta > 0 else -1)
                if inst.sample_path in self.wav_files:
                    idx = (self.wav_files.index(inst.sample_path) + step) % len(self.wav_files)
                else:
                    idx = 0 if delta > 0 else len(self.wav_files) - 1
                self._apply_wav_to_inst(inst, self.wav_files[idx])
                return

            if inst.source_type in SOURCE_PRESETS:
                idx = (SOURCE_PRESETS.index(inst.source_type) + delta) % len(SOURCE_PRESETS)
            else:
                idx = 0 if delta > 0 else len(SOURCE_PRESETS) - 1
            src = SOURCE_PRESETS[idx]
            inst.source_type = src
            self._last_osc_by_inst[self.state.active_inst] = src
            if src == "OSC:CUSTOM":
                inst.name = f"OSC:{inst.osc_params['wave'][:3]}"
            else:
                inst.name = src.split(":")[-1]
            inst.sample_name = inst.name
            inst.dirty = True
            self.audio.rebuild_instrument_safe(self.state.active_inst)
        elif self.param_row == 1:  # VOLUME
            step = 0.15 if coarse else 0.05
            inst.volume = round(max(0.0, min(1.0, inst.volume + delta * step)), 2)
            inst.dirty = True
        elif self.param_row == 2:  # DECAY
            step = 0.10 if coarse else 0.02
            inst.decay = round(max(0.08, min(0.90, inst.decay + delta * step)), 2)
            self.audio.rebuild_instrument_safe(self.state.active_inst)
        elif self.param_row == 3:  # PITCH
            step = 12 if coarse else 1
            inst.pitch_semi = max(-24, min(24, inst.pitch_semi + delta * step))
        elif self.param_row == 4:  # ROOT NOTE
            step = 12 if coarse else 1
            inst.root_note = max(36, min(84, inst.root_note + delta * step))

    def _handle_fx_tiles(self, inp, inst):
        slot = inst.fx_slots[self.fx_row]

        if inp.is_held("A"):
            if inp.pressed("UP") or inp.pressed("DOWN"):
                self._a_used_as_mod = True
                old_cmd = slot["cmd"]
                cur = old_cmd if old_cmd in INST_FX_CMDS else "---"
                delta = 1 if inp.pressed("UP") else -1
                new_cmd = INST_FX_CMDS[(INST_FX_CMDS.index(cur) + delta) % len(INST_FX_CMDS)]
                slot["cmd"] = new_cmd
                slot["enabled"] = (new_cmd != "---")
                if new_cmd == "---":
                    slot["val"] = 0
                elif slot["val"] == 0:
                    slot["val"] = FX_DEFAULT_VALS.get(new_cmd, 0)
                if old_cmd in ("VIB", "BND") or new_cmd in ("VIB", "BND"):
                    self.audio.rebuild_instrument_safe(self.state.active_inst)
                    self._audition_if_stopped()
                return

            if inp.pressed("LEFT") or inp.pressed("RIGHT"):
                self._a_used_as_mod = True
                step = 16 if (inp.is_held("L1") or inp.is_held("L2")) else 1
                delta = step if inp.pressed("RIGHT") else -step
                slot["val"] = (slot["val"] + delta) & 0xFF
                if slot["enabled"] and slot["cmd"] in ("VIB", "BND"):
                    self.audio.rebuild_instrument_safe(self.state.active_inst)
                    self._audition_if_stopped()
                return

        if inp.released("A") and not self._a_used_as_mod:
            if slot["cmd"] == "---":
                slot["cmd"] = "ARP"
                slot["enabled"] = True
                if slot["val"] == 0:
                    slot["val"] = FX_DEFAULT_VALS["ARP"]
            else:
                slot["enabled"] = not slot["enabled"]
                if slot["enabled"] and slot["val"] == 0:
                    slot["val"] = FX_DEFAULT_VALS.get(slot["cmd"], 0)
            if slot["cmd"] in ("VIB", "BND"):
                self.audio.rebuild_instrument_safe(self.state.active_inst)
                self._audition_if_stopped()
            self.state.show_toast(
                f"FX{self.fx_row + 1} {slot['cmd']} {'ON' if slot['enabled'] else 'OFF'}", 0.9
            )
            return

        if inp.pressed("B"):
            was_bake = slot["enabled"] and slot["cmd"] in ("VIB", "BND")
            slot["cmd"] = "---"
            slot["val"] = 0
            slot["enabled"] = False
            if was_bake:
                self.audio.rebuild_instrument_safe(self.state.active_inst)
                self._audition_if_stopped()
            return

        if not inp.is_held("A") and not inp.is_held("SELECT"):
            if inp.pressed("UP"):
                self.fx_row = (self.fx_row - 1) % 4
            elif inp.pressed("DOWN"):
                self.fx_row = (self.fx_row + 1) % 4
            elif inp.pressed("LEFT") or inp.pressed("RIGHT"):
                self.pane = 0

    def draw(self, screen):
        self._draw_preset_bar(screen)
        self._draw_base_params(screen)
        self._draw_fx_tiles(screen)

    def _draw_preset_bar(self, screen):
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
            has_fx = any(sl["enabled"] and sl["cmd"] != "---" for sl in inst.fx_slots)

            bg = ui.cursor_bg if is_act else ui.panel_alt
            border_col = ui.accent if is_act else ui.border
            pygame.draw.rect(screen, bg, (bx, by, slot_w, 36))
            pygame.draw.rect(screen, border_col, (bx, by, slot_w, 36), 1)

            id_col = ui.accent if is_act else ui.dim
            screen.blit(ui.f_xs.render(f"I{i + 1:02d}", True, id_col), (bx + 5, by + 3))
            if has_fx:
                pygame.draw.circle(screen, ui.accent2, (bx + slot_w - 8, by + 8), 3)
            name_col = ui.ink if is_act else ui.dim
            screen.blit(ui.f_xs.render(inst.name[:8], True, name_col), (bx + 5, by + 18))

    def _draw_base_params(self, screen):
        s = self.state
        ui = self.ui
        inst = s.instruments[s.active_inst]
        is_focus = (self.pane == 0)

        px, py, pw, ph = 6, ROOM_Y + 58, 294, ROOM_H - 64
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.accent if is_focus else ui.border, (px, py, pw, ph), 1)

        hdr = f"BASE PARAMS  I{inst.index + 1:02d}"
        screen.blit(ui.f_md.render(hdr, True, ui.accent if is_focus else ui.ink), (px + 12, py + 10))
        pygame.draw.line(screen, ui.border, (px + 8, py + 34), (px + pw - 8, py + 34))

        src_lbl = (
            f"[SMP] {inst.sample_name[:10]}"
            if inst.source_type == "WAV"
            else f"[OSC] {inst.source_type.split(':')[-1]}"
        )
        values = (
            src_lbl,
            f"{int(round(inst.volume * 100)):3d}%",
            f"{inst.decay:.2f}s",
            f"{inst.pitch_semi:+03d} ST",
            f"{midi_to_str(inst.root_note)} ({inst.root_note})",
        )

        ry0 = py + 48
        row_h = 48
        for idx, name in enumerate(self.BASE_PARAMS):
            ry = ry0 + idx * row_h
            is_sel = (idx == self.param_row)
            if is_sel and is_focus:
                pygame.draw.rect(screen, ui.cursor_bg, (px + 10, ry, pw - 20, row_h - 6))
                pygame.draw.rect(screen, ui.accent, (px + 10, ry, pw - 20, row_h - 6), 1)
            else:
                pygame.draw.rect(screen, ui.panel_alt, (px + 10, ry, pw - 20, row_h - 6))

            screen.blit(ui.f_xs.render(name, True, ui.accent if (is_sel and is_focus) else ui.dim), (px + 20, ry + 5))
            v_surf = ui.f_md.render(values[idx], True, ui.accent2 if is_sel else ui.ink)
            screen.blit(v_surf, (px + pw - v_surf.get_width() - 22, ry + 13))

        # Indicazione esplicita stanza di editing (WAV -> SX, OSC:CUSTOM -> SX-SX)
        if inst.source_type == "WAV":
            route_str = "A:OSC/SMP  A+LR:WAV  EDIT:SX(SMP)"
            route_col = ui.play
        elif inst.source_type == "OSC:CUSTOM":
            route_str = "A:OSC/SMP  A+LR:PRESET  EDIT:SX-SX(OSC)"
            route_col = ui.accent
        else:
            route_str = "A:OSC/SMP  A+LR:PRESET  B:SCAN WAV"
            route_col = ui.dim
        screen.blit(ui.f_xs.render(route_str, True, route_col), (px + 12, py + ph - 44))

        # Mini info pre-bake in basso al pannello sinistro
        baked_fx = [sl["cmd"] for sl in inst.fx_slots if sl["enabled"] and sl["cmd"] in ("VIB", "BND")]
        bake_str = f"PRE-BAKE: {'+'.join(baked_fx) if baked_fx else 'CLEAN OSC'}"
        screen.blit(ui.f_xs.render(bake_str, True, ui.play if baked_fx else ui.dim), (px + 12, py + ph - 24))

    def _draw_fx_tiles(self, screen):
        s = self.state
        ui = self.ui
        inst = s.instruments[s.active_inst]
        is_focus = (self.pane == 1)

        px, py, pw, ph = 306, ROOM_Y + 58, 328, ROOM_H - 64
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.accent if is_focus else ui.border, (px, py, pw, ph), 1)

        screen.blit(ui.f_md.render("LSDJ FX TILES", True, ui.accent if is_focus else ui.ink), (px + 12, py + 10))
        screen.blit(ui.f_xs.render("4 SLOTS", True, ui.dim), (px + pw - 60, py + 13))
        pygame.draw.line(screen, ui.border, (px + 8, py + 34), (px + pw - 8, py + 34))

        ry0 = py + 46
        tile_h = 62
        for idx, slot in enumerate(inst.fx_slots):
            ry = ry0 + idx * tile_h
            is_sel = (idx == self.fx_row)
            cmd = slot["cmd"]
            val = slot["val"]
            on = slot["enabled"] and cmd != "---"

            bg = ui.cursor_bg if (is_sel and is_focus) else ui.panel_alt
            bcol = ui.accent if (is_sel and is_focus) else (ui.accent2 if on else ui.border)
            pygame.draw.rect(screen, bg, (px + 10, ry, pw - 20, tile_h - 6))
            pygame.draw.rect(screen, bcol, (px + 10, ry, pw - 20, tile_h - 6), 1)

            screen.blit(ui.f_sm.render(f"FX{idx + 1}", True, ui.accent2 if is_sel else ui.dim), (px + 20, ry + 10))

            # Badge stato ON / OFF
            badge_col = ui.play if on else ui.dim
            badge_bg = (22, 42, 28) if on else ui.bg
            pygame.draw.rect(screen, badge_bg, (px + 60, ry + 8, 36, 18))
            screen.blit(ui.f_xs.render("ON" if on else "OFF", True, badge_col), (px + 68, ry + 10))

            # Comando e Valore Hex
            cmd_col = ui.ink if on else ui.dim
            val_col = ui.accent2 if on else ui.dim
            screen.blit(ui.f_lg.render(f"{cmd:3s}", True, cmd_col), (px + 120, ry + 6))
            screen.blit(ui.f_lg.render(f"{val:02X}", True, val_col), (px + 205, ry + 6))

            # Descrizione compatta dentro il tassello selezionato
            desc = FX_DESCRIPTIONS.get(cmd, "")
            screen.blit(ui.f_xs.render(desc[:42], True, ui.ink if is_sel else ui.dim), (px + 20, ry + 34))
