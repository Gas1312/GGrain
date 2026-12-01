import time
import pygame
from core_state import (
    NUM_TRACKS, SONG_ROWS, NUM_CHAINS, CHAIN_ROWS, NUM_PHRASES, PHRASE_STEPS, NUM_INSTS,
    PHRASE_FX_CMDS, midi_to_str
)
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


class RoomTracker:
    """DX: Split-screen CHAIN (sinistra) + PHRASE (destra) con selezione blocco X."""

    DOUBLE_TAP_SEC = 0.32
    ENTER_PHRASE_DELAY = 0.22

    def __init__(self, state, audio, ui):
        self.state = state
        self.audio = audio
        self.ui = ui
        self.chain_col = 0  # 0: PHR, 1: TSP
        self._a_used_as_mod = False
        self._last_chain_a_tap = None  # (ts, chain_id, chain_row)
        self._last_song_a_tap = None   # (ts, song_row, track)
        self._pending_enter_phrase = None  # (deadline, chain_id, chain_row)

        # Selezione blocco stile LSDJ su X in PHRASE
        self.selecting = False
        self.sel_anchor = 0
        self.sel_end = 0
        self.menu_open = False
        self.menu_cursor = 0

    def cancel_modals(self):
        """Azzera selezione blocco, timer doppia A e mini-menu al cambio stanza."""
        self.selecting = False
        self.menu_open = False
        self._pending_enter_phrase = None
        self._last_chain_a_tap = None
        self._last_song_a_tap = None

    def hint_text(self):
        s = self.state
        if self.menu_open:
            return "UD:CHOICE  A:CONFIRM  B:CANCEL"
        if s.tracker_pane == "CHAIN":
            if s.song_grid[s.song_row][s.active_track] < 0:
                return "EMPTY SONG ROW  A:ASSIGN  AA/X:NEW CHAIN  L2/R2:ROW"
            return "L2/R2:ROW/CHN  AA:NEW PHR  A+UD:PHR  A+LR:TSP  X:CLONE  Y:PHR"
        if s.chains[s.chain_id][s.chain_row].phrase < 0:
            return "EMPTY CHAIN ROW  A:ASSIGN  AA/X:NEW  LEFT/Y:CHAIN  L2/R2:ROW"
        if s.phrase_col == 3:
            return "A+UD:FX CMD  A+LR:FX VAL(L1:+-16)  B:CLR FX  L2/R2:ROW  Y:CHN"
        return "A+UD:EDIT  A+LR:INST  A+R1+LR:LVL  X(HOLD):BLK  L2/R2:ROW  Y:CHN"

    def _process_pending_phrase_enter(self, inp):
        if self._pending_enter_phrase is None:
            return
        s = self.state
        deadline, p_cid, p_crow = self._pending_enter_phrase
        if inp.pressed("A") and s.tracker_pane == "CHAIN" and s.chain_id == p_cid and s.chain_row == p_crow:
            # 2a pressione A dentro la finestra: lascia che il release gestisca il doppio tap
            self._pending_enter_phrase = None
            return
        for btn in ("B", "X", "Y", "L1", "R1", "L2", "R2", "UP", "DOWN", "LEFT", "RIGHT"):
            if inp.pressed(btn):
                self._pending_enter_phrase = None
                self._last_chain_a_tap = None
                return
        if time.monotonic() >= deadline:
            self._pending_enter_phrase = None
            self._last_chain_a_tap = None
            if (
                s.tracker_pane == "CHAIN"
                and s.song_grid[s.song_row][s.active_track] >= 0
                and s.chain_id == p_cid
                and s.chain_row == p_crow
                and s.chains[p_cid][p_crow].phrase >= 0
            ):
                s.tracker_pane = "PHRASE"

    def handle_input(self, inp):
        s = self.state

        if self.menu_open:
            self._handle_block_menu(inp)
            return

        self._process_pending_phrase_enter(inp)

        if inp.pressed("A"):
            self._a_used_as_mod = False

        # Cambio traccia (L1/R1) e cambio riga Song/Chain (L2/R2) senza tornare a CENTER
        if not inp.is_held("A") and not inp.is_held("SELECT") and not self.selecting:
            if inp.pressed("L1"):
                self.cancel_modals()
                s.active_track = (s.active_track - 1) % NUM_TRACKS
                self._sync_chain_to_active_track()
            elif inp.pressed("R1"):
                self.cancel_modals()
                s.active_track = (s.active_track + 1) % NUM_TRACKS
                self._sync_chain_to_active_track()
            elif inp.pressed("L2"):
                self.cancel_modals()
                s.song_row = (s.song_row - 1) % SONG_ROWS
                self._sync_chain_to_active_track(announce=True)
                return
            elif inp.pressed("R2"):
                self.cancel_modals()
                s.song_row = (s.song_row + 1) % SONG_ROWS
                self._sync_chain_to_active_track(announce=True)
                return

        # Switch rapido tra CHAIN e PHRASE con Y
        if inp.pressed("Y") and not inp.is_held("A"):
            self.cancel_modals()
            if s.song_grid[s.song_row][s.active_track] >= 0:
                s.tracker_pane = "PHRASE" if s.tracker_pane == "CHAIN" else "CHAIN"
            return

        if s.tracker_pane == "CHAIN":
            self._handle_chain_pane(inp)
        else:
            self._handle_phrase_pane(inp)

    def _sync_chain_to_active_track(self, announce=False):
        s = self.state
        cid = s.song_grid[s.song_row][s.active_track]
        if cid >= 0:
            s.chain_id = cid
            s.last_chain_id = cid
            crow = s.chains[cid][s.chain_row]
            if crow.phrase >= 0:
                s.phrase_id = crow.phrase
            else:
                found = False
                for r, row_obj in enumerate(s.chains[cid]):
                    if row_obj.phrase >= 0:
                        s.chain_row = r
                        s.phrase_id = row_obj.phrase
                        found = True
                        break
                if not found:
                    s.tracker_pane = "CHAIN"
            if announce:
                s.show_toast(f"ROW {s.song_row:02X}: C{cid:02X}", 0.9)
        else:
            s.tracker_pane = "CHAIN"
            if announce:
                s.show_toast(f"ROW {s.song_row:02X}: EMPTY", 0.9)

    def _activate_step_default(self, step_obj):
        """Attiva uno step vuoto con gli ultimi valori usati."""
        s = self.state
        step_obj.active = True
        step_obj.note = s.last_note
        step_obj.inst = s.last_inst
        step_obj.vol = s.last_vol

    def _handle_empty_song_row_in_chain(self, inp):
        s = self.state
        if inp.is_held("A"):
            step = 16 if (inp.is_held("L1") or inp.is_held("L2")) else 1
            if inp.pressed("UP") or inp.pressed("DOWN"):
                self._a_used_as_mod = True
                self._last_song_a_tap = None
                cid = s.last_chain_id if inp.pressed("UP") else max(0, s.last_chain_id - step)
                s.song_grid[s.song_row][s.active_track] = cid
                s.last_chain_id = cid
                s.chain_id = cid
                return

        if inp.released("A") and not self._a_used_as_mod:
            now = time.monotonic()
            pos = (s.song_row, s.active_track)
            if (
                self._last_song_a_tap is not None
                and (now - self._last_song_a_tap[0]) <= self.DOUBLE_TAP_SEC
                and self._last_song_a_tap[1:] == pos
            ):
                self._last_song_a_tap = None
                s.create_new_song_cell(s.song_row, s.active_track)
                return
            self._last_song_a_tap = (now, s.song_row, s.active_track)
            s.song_grid[s.song_row][s.active_track] = s.last_chain_id
            s.chain_id = s.last_chain_id
            return

        if inp.pressed("X"):
            self._last_song_a_tap = None
            s.clone_or_create_song_cell(s.song_row, s.active_track)
            return

    def _handle_chain_pane(self, inp):
        s = self.state
        if self._last_song_a_tap is not None:
            if (time.monotonic() - self._last_song_a_tap[0]) > self.DOUBLE_TAP_SEC or self._last_song_a_tap[1:] != (s.song_row, s.active_track):
                self._last_song_a_tap = None

        if s.song_grid[s.song_row][s.active_track] < 0 or self._last_song_a_tap is not None:
            if inp.is_held("A") or inp.released("A") or inp.pressed("X") or s.song_grid[s.song_row][s.active_track] < 0:
                self._handle_empty_song_row_in_chain(inp)
                return
            self._last_song_a_tap = None

        crow = s.chains[s.chain_id][s.chain_row]

        if inp.is_held("A"):
            step = 16 if (inp.is_held("L1") or inp.is_held("L2")) else 1
            if inp.pressed("UP") or inp.pressed("DOWN"):
                self._a_used_as_mod = True
                self._last_chain_a_tap = None
                self._pending_enter_phrase = None
                delta = step if inp.pressed("UP") else -step
                if crow.phrase < 0:
                    crow.phrase = s.last_phrase_id
                else:
                    crow.phrase = max(0, min(NUM_PHRASES - 1, crow.phrase + delta))
                s.last_phrase_id = crow.phrase
                s.phrase_id = crow.phrase
                return
            if inp.pressed("LEFT") or inp.pressed("RIGHT"):
                self._a_used_as_mod = True
                self._last_chain_a_tap = None
                self._pending_enter_phrase = None
                delta = 1 if inp.pressed("RIGHT") else -1
                crow.transpose = max(-24, min(24, crow.transpose + delta))
                return

        if inp.released("A") and not self._a_used_as_mod:
            now = time.monotonic()
            pos = (s.chain_id, s.chain_row)
            if (
                self._last_chain_a_tap is not None
                and (now - self._last_chain_a_tap[0]) <= self.DOUBLE_TAP_SEC
                and self._last_chain_a_tap[1:] == pos
            ):
                self._last_chain_a_tap = None
                self._pending_enter_phrase = None
                s.create_new_chain_phrase(s.chain_id, s.chain_row)
                return

            self._last_chain_a_tap = (now, s.chain_id, s.chain_row)
            if crow.phrase < 0:
                crow.phrase = s.last_phrase_id
                s.phrase_id = crow.phrase
            else:
                s.last_phrase_id = crow.phrase
                s.phrase_id = crow.phrase
                self._pending_enter_phrase = (now + self.ENTER_PHRASE_DELAY, s.chain_id, s.chain_row)
            return

        if inp.pressed("B"):
            self._last_chain_a_tap = None
            crow.phrase = -1
            crow.transpose = 0
            return

        if inp.pressed("X"):
            self._last_chain_a_tap = None
            s.clone_or_create_chain_row(s.chain_id, s.chain_row)
            return

        if not inp.is_held("A") and not inp.is_held("SELECT"):
            if inp.pressed("UP"):
                self._last_chain_a_tap = None
                s.chain_row = (s.chain_row - 1) % CHAIN_ROWS
                self._preview_chain_row_phrase()
            elif inp.pressed("DOWN"):
                self._last_chain_a_tap = None
                s.chain_row = (s.chain_row + 1) % CHAIN_ROWS
                self._preview_chain_row_phrase()
            elif inp.pressed("LEFT"):
                self._last_chain_a_tap = None
                self.chain_col = 0
            elif inp.pressed("RIGHT"):
                self._last_chain_a_tap = None
                if self.chain_col == 0:
                    self.chain_col = 1
                else:
                    s.tracker_pane = "PHRASE"
                    s.phrase_col = 0

    def _preview_chain_row_phrase(self):
        pid = self.state.chains[self.state.chain_id][self.state.chain_row].phrase
        if pid >= 0:
            self.state.phrase_id = pid

    def _handle_phrase_pane(self, inp):
        s = self.state
        cur_pid = s.chains[s.chain_id][s.chain_row].phrase
        if cur_pid < 0:
            if inp.released("A") and not self._a_used_as_mod:
                s.chains[s.chain_id][s.chain_row].phrase = s.last_phrase_id
                s.phrase_id = s.last_phrase_id
            elif inp.pressed("X") and not inp.is_held("A"):
                s.clone_or_create_chain_row(s.chain_id, s.chain_row)
            elif not inp.is_held("A") and not inp.is_held("SELECT") and inp.pressed("LEFT"):
                s.tracker_pane = "CHAIN"
                self.chain_col = 1
            return

        s.phrase_id = cur_pid
        step_obj = s.phrases[cur_pid][s.phrase_step]

        # Selezione blocco con X (tap o hold + UP/DOWN)
        if inp.pressed("X") and not inp.is_held("A"):
            self.selecting = True
            self.sel_anchor = s.phrase_step
            self.sel_end = s.phrase_step
            return

        if self.selecting:
            if inp.is_held("X"):
                if inp.pressed("UP"):
                    s.phrase_step = max(0, s.phrase_step - 1)
                    self.sel_end = s.phrase_step
                elif inp.pressed("DOWN"):
                    s.phrase_step = min(PHRASE_STEPS - 1, s.phrase_step + 1)
                    self.sel_end = s.phrase_step
                return
            else:
                self.selecting = False
                self.menu_open = True
                self.menu_cursor = 0
                return

        if inp.is_held("A"):
            if inp.pressed("UP") or inp.pressed("DOWN"):
                self._a_used_as_mod = True
                is_up = inp.pressed("UP")
                if s.phrase_col == 3:
                    cur_cmd = step_obj.fx_cmd if step_obj.fx_cmd in PHRASE_FX_CMDS else "---"
                    delta = 1 if is_up else -1
                    nxt_cmd = PHRASE_FX_CMDS[(PHRASE_FX_CMDS.index(cur_cmd) + delta) % len(PHRASE_FX_CMDS)]
                    if nxt_cmd == "---":
                        step_obj.fx_cmd = ""
                        step_obj.fx_val = 0
                    else:
                        step_obj.fx_cmd = nxt_cmd
                        if step_obj.fx_val == 0:
                            step_obj.fx_val = FX_DEFAULT_VALS.get(nxt_cmd, 0)
                    return

                was_active = step_obj.active
                if not was_active:
                    self._activate_step_default(step_obj)

                if s.phrase_col == 0:  # NOTE
                    semi_step = 12 if (inp.is_held("L1") or inp.is_held("L2")) else 1
                    if was_active:
                        delta = semi_step if is_up else -semi_step
                        step_obj.note = max(24, min(108, step_obj.note + delta))
                    s.last_note = step_obj.note
                    s.active_inst = step_obj.inst
                    if not s.playing:
                        self.audio.audition(step_obj.inst, step_obj.note, step_obj.vol)
                elif s.phrase_col == 1:  # INST
                    if was_active:
                        delta = 1 if is_up else -1
                        step_obj.inst = (step_obj.inst + delta) % NUM_INSTS
                    s.last_inst = step_obj.inst
                    s.active_inst = step_obj.inst
                    if not s.playing:
                        self.audio.audition(step_obj.inst, step_obj.note, step_obj.vol)
                elif s.phrase_col == 2:  # LVL
                    if was_active:
                        delta = 1 if is_up else -1
                        step_obj.vol = max(0, min(15, step_obj.vol + delta))
                    s.last_vol = step_obj.vol
                    s.show_toast(f"LEVEL: {step_obj.vol:X}/F", 0.9)
                return

            if inp.pressed("LEFT") or inp.pressed("RIGHT"):
                self._a_used_as_mod = True
                if s.phrase_col == 3:
                    step = 16 if (inp.is_held("L1") or inp.is_held("L2")) else 1
                    delta = step if inp.pressed("RIGHT") else -step
                    step_obj.fx_val = (step_obj.fx_val + delta) & 0xFF
                    return

                delta = 1 if inp.pressed("RIGHT") else -1
                if not step_obj.active:
                    self._activate_step_default(step_obj)

                if inp.is_held("R1") or inp.is_held("R2"):
                    step_obj.vol = max(0, min(15, step_obj.vol + delta))
                    s.last_vol = step_obj.vol
                    s.show_toast(f"LEVEL: {step_obj.vol:X}/F", 0.9)
                else:
                    step_obj.inst = (step_obj.inst + delta) % NUM_INSTS
                    s.last_inst = step_obj.inst
                    s.active_inst = step_obj.inst
                    if not s.playing:
                        self.audio.audition(step_obj.inst, step_obj.note, step_obj.vol)
                return

        if inp.released("A") and not self._a_used_as_mod:
            if not step_obj.active:
                self._activate_step_default(step_obj)
            else:
                s.last_note = step_obj.note
                s.last_inst = step_obj.inst
                s.last_vol = step_obj.vol
                s.active_inst = step_obj.inst
            if not s.playing:
                self.audio.audition(step_obj.inst, step_obj.note, step_obj.vol)
            return

        if inp.pressed("B"):
            if s.phrase_col == 3:
                step_obj.fx_cmd = ""
                step_obj.fx_val = 0
                return
            if step_obj.active:
                step_obj.active = False
            elif not s.playing:
                self.audio.audition(s.last_inst, s.last_note, s.last_vol)
            return

        if not inp.is_held("A") and not inp.is_held("SELECT"):
            if inp.pressed("UP"):
                s.phrase_step = (s.phrase_step - 1) % PHRASE_STEPS
            elif inp.pressed("DOWN"):
                s.phrase_step = (s.phrase_step + 1) % PHRASE_STEPS
            elif inp.pressed("LEFT"):
                if s.phrase_col > 0:
                    s.phrase_col -= 1
                else:
                    s.tracker_pane = "CHAIN"
                    self.chain_col = 1
            elif inp.pressed("RIGHT"):
                s.phrase_col = min(3, s.phrase_col + 1)

    def _handle_block_menu(self, inp):
        s = self.state
        lo = min(self.sel_anchor, self.sel_end)
        hi = max(self.sel_anchor, self.sel_end)

        if inp.pressed("UP"):
            self.menu_cursor = (self.menu_cursor - 1) % 4
        elif inp.pressed("DOWN"):
            self.menu_cursor = (self.menu_cursor + 1) % 4
        elif inp.pressed("B") or inp.pressed("X"):
            self.menu_open = False
        elif inp.pressed("A"):
            if self.menu_cursor == 0:  # COPY
                s.phrase_clipboard = [s.phrases[s.phrase_id][i].copy() for i in range(lo, hi + 1)]
                s.show_toast(f"COPIED {len(s.phrase_clipboard)} STEPS")
            elif self.menu_cursor == 1:  # PASTE
                if s.phrase_clipboard:
                    for offset, copied in enumerate(s.phrase_clipboard):
                        dst = lo + offset
                        if dst < PHRASE_STEPS:
                            s.phrases[s.phrase_id][dst] = copied.copy()
                    s.show_toast(f"PASTED {len(s.phrase_clipboard)} STEPS")
                else:
                    s.show_toast("CLIPBOARD EMPTY")
            elif self.menu_cursor == 2:  # CLEAR
                for i in range(lo, hi + 1):
                    st = s.phrases[s.phrase_id][i]
                    st.active = False
                    st.fx_cmd = ""
                    st.fx_val = 0
                s.show_toast(f"CLEARED {hi - lo + 1} STEPS")
            self.menu_open = False

    def draw(self, screen):
        self._draw_chain_pane(screen)
        self._draw_phrase_pane(screen)
        if self.menu_open:
            self.ui.draw_block_menu(self.menu_cursor, bool(self.state.phrase_clipboard))

    def _draw_chain_pane(self, screen):
        s = self.state
        ui = self.ui
        is_focus = (s.tracker_pane == "CHAIN")
        px, py, pw, ph = 6, ROOM_Y + 4, 214, ROOM_H - 8
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.accent if is_focus else ui.border, (px, py, pw, ph), 1)

        cur_song_cid = s.song_grid[s.song_row][s.active_track]
        if cur_song_cid < 0:
            screen.blit(ui.f_md.render(f"SONG R{s.song_row:02X}:--", True, ui.dim), (px + 10, py + 7))
            screen.blit(ui.f_xs.render(f"T{s.active_track + 1}", True, ui.track_colors[s.active_track]), (px + pw - 28, py + 9))
            pygame.draw.line(screen, ui.border, (px + 6, py + 48), (px + pw - 6, py + 48))
            m1 = ui.f_sm.render("EMPTY SONG CELL", True, ui.accent2)
            m2 = ui.f_xs.render("[A] ASSIGN  [AA/X] NEW", True, ui.ink)
            m3 = ui.f_xs.render("L2/R2: SONG ROW +/-", True, ui.dim)
            screen.blit(m1, (px + (pw - m1.get_width()) // 2, py + 150))
            screen.blit(m2, (px + (pw - m2.get_width()) // 2, py + 178))
            screen.blit(m3, (px + (pw - m3.get_width()) // 2, py + 206))
            return

        hdr = f"CHAIN C{s.chain_id:02X}"
        screen.blit(ui.f_md.render(hdr, True, ui.accent if is_focus else ui.ink), (px + 10, py + 7))
        screen.blit(ui.f_xs.render(f"R{s.song_row:02X}", True, ui.dim), (px + 128, py + 9))
        screen.blit(ui.f_xs.render(f"T{s.active_track + 1}", True, ui.track_colors[s.active_track]), (px + pw - 28, py + 9))

        hy = py + 32
        screen.blit(ui.f_xs.render("RW", True, ui.dim), (px + 10, hy))
        screen.blit(ui.f_xs.render("PHR", True, ui.dim), (px + 54, hy))
        screen.blit(ui.f_xs.render("TSP", True, ui.dim), (px + 128, hy))
        pygame.draw.line(screen, ui.border, (px + 6, hy + 16), (px + pw - 6, hy + 16))

        row_h = 22
        ry0 = hy + 22
        playing_this_chain = (
            s.playing and s.song_grid[s.play_song_row[s.active_track]][s.active_track] == s.chain_id
        )

        for r in range(CHAIN_ROWS):
            ry = ry0 + r * row_h
            if r % 2 == 1:
                pygame.draw.rect(screen, ui.panel_alt, (px + 6, ry, pw - 12, row_h - 1))

            crow = s.chains[s.chain_id][r]
            is_row = (r == s.chain_row)
            is_play = (playing_this_chain and s.play_chain_row[s.active_track] == r)

            if is_row and is_focus:
                cx = px + (48 if self.chain_col == 0 else 120)
                cw = 58 if self.chain_col == 0 else 66
                pygame.draw.rect(screen, ui.cursor_bg, (cx, ry + 1, cw, row_h - 3))
                pygame.draw.rect(screen, ui.accent, (cx, ry + 1, cw, row_h - 3), 1)
            elif is_row:
                pygame.draw.rect(screen, ui.panel_alt, (px + 48, ry + 1, 140, row_h - 3))

            screen.blit(ui.f_sm.render(f"{r:02X}", True, ui.play if is_play else (ui.accent2 if is_row else ui.dim)), (px + 10, ry + 3))
            if is_play:
                screen.blit(ui.f_xs.render(">", True, ui.play), (px + 32, ry + 4))

            phr_str = f"{crow.phrase:02X}" if crow.phrase >= 0 else "--"
            phr_col = ui.ink if crow.phrase >= 0 else ui.dim
            tsp_str = f"{crow.transpose:+03d}" if crow.phrase >= 0 else "---"
            tsp_col = ui.accent2 if (crow.phrase >= 0 and crow.transpose != 0) else ui.dim

            screen.blit(ui.f_sm.render(phr_str, True, phr_col), (px + 58, ry + 3))
            screen.blit(ui.f_sm.render(tsp_str, True, tsp_col), (px + 128, ry + 3))

    def _draw_phrase_pane(self, screen):
        s = self.state
        ui = self.ui
        is_focus = (s.tracker_pane == "PHRASE")
        px, py, pw, ph = 226, ROOM_Y + 4, 408, ROOM_H - 8
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.accent if is_focus else ui.border, (px, py, pw, ph), 1)

        if s.song_grid[s.song_row][s.active_track] < 0:
            screen.blit(ui.f_md.render("PHRASE --", True, ui.dim), (px + 10, py + 7))
            msg1 = ui.f_md.render("NO CHAIN ON ROW", True, ui.dim)
            msg2 = ui.f_xs.render("PRESS A / AA IN LEFT PANE OR L2/R2", True, ui.dim)
            screen.blit(msg1, (px + (pw - msg1.get_width()) // 2, py + 166))
            screen.blit(msg2, (px + (pw - msg2.get_width()) // 2, py + 196))
            return

        cur_pid = s.chains[s.chain_id][s.chain_row].phrase
        if cur_pid < 0:
            screen.blit(ui.f_md.render("PHRASE --", True, ui.dim), (px + 10, py + 7))
            msg1 = ui.f_md.render("EMPTY CHAIN ROW", True, ui.accent2)
            msg2 = ui.f_sm.render("[A] ASSIGN  /  [AA/X] NEW", True, ui.ink)
            msg3 = ui.f_xs.render("PRESS LEFT OR Y FOR CHAIN", True, ui.dim)
            screen.blit(msg1, (px + (pw - msg1.get_width()) // 2, py + 160))
            screen.blit(msg2, (px + (pw - msg2.get_width()) // 2, py + 190))
            screen.blit(msg3, (px + (pw - msg3.get_width()) // 2, py + 218))
            return

        s.phrase_id = cur_pid
        hdr = f"PHRASE P{cur_pid:02X}"
        screen.blit(ui.f_md.render(hdr, True, ui.accent if is_focus else ui.ink), (px + 10, py + 7))

        cur_inst = s.instruments[s.active_inst]
        inst_badge = ui.f_xs.render(f"I{cur_inst.index + 1:02d} {cur_inst.name}", True, ui.accent2)
        screen.blit(inst_badge, (px + pw - inst_badge.get_width() - 10, py + 9))

        hy = py + 32
        cols = ((10, "ST"), (58, "NOTE"), (138, "INST"), (248, "LVL"), (314, "FX"))
        for cx_off, title in cols:
            screen.blit(ui.f_xs.render(title, True, ui.dim), (px + cx_off, hy))
        pygame.draw.line(screen, ui.border, (px + 6, hy + 16), (px + pw - 6, hy + 16))

        row_h = 22
        ry0 = hy + 22
        sel_lo = min(self.sel_anchor, self.sel_end)
        sel_hi = max(self.sel_anchor, self.sel_end)
        show_sel = self.selecting or self.menu_open

        # Evidenzia playhead se la traccia attiva sta suonando questa Phrase
        playing_this_phrase = False
        if s.playing:
            sr = s.play_song_row[s.active_track]
            cid = s.song_grid[sr][s.active_track]
            if cid >= 0 and s.chains[cid][s.play_chain_row[s.active_track]].phrase == s.phrase_id:
                playing_this_phrase = True

        col_rects = ((52, 64), (132, 96), (242, 48), (308, 86))

        for st_idx in range(PHRASE_STEPS):
            ry = ry0 + st_idx * row_h
            if st_idx % 2 == 1:
                pygame.draw.rect(screen, ui.panel_alt, (px + 6, ry, pw - 12, row_h - 1))

            st = s.phrases[s.phrase_id][st_idx]
            is_cur = (st_idx == s.phrase_step)
            is_play = (playing_this_phrase and s.play_step[s.active_track] == st_idx)
            in_sel = show_sel and (sel_lo <= st_idx <= sel_hi)

            if is_cur and is_focus:
                cx_off, cw = col_rects[s.phrase_col]
                pygame.draw.rect(screen, ui.cursor_bg, (px + cx_off, ry + 1, cw, row_h - 3))
                pygame.draw.rect(screen, ui.accent, (px + cx_off, ry + 1, cw, row_h - 3), 1)
            if in_sel:
                pygame.draw.line(screen, ui.accent2, (px + 50, ry + row_h - 2), (px + pw - 14, ry + row_h - 2), 2)

            st_col = ui.play if is_play else (ui.accent2 if is_cur else ui.dim)
            screen.blit(ui.f_sm.render(f"{st_idx:02X}", True, st_col), (px + 10, ry + 3))
            if is_play:
                screen.blit(ui.f_xs.render(">", True, ui.play), (px + 34, ry + 4))

            if st.active:
                note_txt = midi_to_str(st.note)
                inst_name = s.instruments[st.inst].name[:5]
                inst_txt = f"I{st.inst + 1:02d} {inst_name}"
                lvl_txt = f"{st.vol:X}"
                n_col = ui.ink
                i_col = ui.track_colors[s.active_track]
                l_col = ui.accent2
            else:
                note_txt = "---"
                inst_txt = "---"
                lvl_txt = "-"
                n_col = i_col = l_col = ui.dim

            screen.blit(ui.f_sm.render(note_txt, True, n_col), (px + 58, ry + 3))
            screen.blit(ui.f_sm.render(inst_txt, True, i_col), (px + 138, ry + 3))
            screen.blit(ui.f_sm.render(lvl_txt, True, l_col), (px + 254, ry + 3))

            has_fx = bool(st.fx_cmd and st.fx_cmd != "---")
            fx_txt = f"{st.fx_cmd} {st.fx_val:02X}" if has_fx else "---"
            fx_col = ui.accent if has_fx else ui.dim
            screen.blit(ui.f_sm.render(fx_txt, True, fx_col), (px + 314, ry + 3))
