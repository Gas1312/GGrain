import time
import pygame
from core_state import NUM_TRACKS, SONG_ROWS, PHRASE_STEPS, midi_to_str
from ui_core import ROOM_Y, ROOM_H


class RoomCenter:
    """CENTER: Song Matrix stile LSDJ (sinistra) + Live Note Monitor 4 corsie (destra)."""

    VISIBLE_ROWS = 16
    DOUBLE_TAP_SEC = 0.32

    def __init__(self, state, audio, ui):
        self.state = state
        self.audio = audio
        self.ui = ui
        self.scroll_row = 0
        self._a_used_as_mod = False
        self._last_a_tap = None  # (ts, row, track)

    def hint_text(self):
        return "SEL+DIR:NAV  A:SEL  AA:NEW  A+UD:CHAIN  B:CLR  X:CLONE  L3:MUTE"

    def handle_input(self, inp):
        s = self.state

        if inp.pressed("A"):
            self._a_used_as_mod = False

        # Track switch rapido con L1 / R1 (quando A non è premuto)
        if not inp.is_held("A"):
            if inp.pressed("L1"):
                self._last_a_tap = None
                s.active_track = (s.active_track - 1) % NUM_TRACKS
            elif inp.pressed("R1"):
                self._last_a_tap = None
                s.active_track = (s.active_track + 1) % NUM_TRACKS

        # Modifica cella con A + UP/DOWN
        if inp.is_held("A"):
            step = 16 if (inp.is_held("L1") or inp.is_held("L2")) else 1
            delta = 0
            if inp.pressed("UP"):
                delta = step
            elif inp.pressed("DOWN"):
                delta = -step

            if delta != 0:
                self._a_used_as_mod = True
                self._last_a_tap = None
                cur = s.song_grid[s.song_row][s.active_track]
                if cur < 0:
                    cur = s.last_chain_id
                else:
                    cur = max(0, min(127, cur + delta))
                s.song_grid[s.song_row][s.active_track] = cur
                s.last_chain_id = cur
                s.chain_id = cur
                return

        # Tap singolo o doppio su A (al rilascio)
        if inp.released("A") and not self._a_used_as_mod:
            now = time.monotonic()
            pos = (s.song_row, s.active_track)
            if (
                self._last_a_tap is not None
                and (now - self._last_a_tap[0]) <= self.DOUBLE_TAP_SEC
                and self._last_a_tap[1:] == pos
            ):
                self._last_a_tap = None
                s.create_new_song_cell(s.song_row, s.active_track)
                return

            self._last_a_tap = (now, s.song_row, s.active_track)
            cur = s.song_grid[s.song_row][s.active_track]
            if cur < 0:
                s.song_grid[s.song_row][s.active_track] = s.last_chain_id
                s.chain_id = s.last_chain_id
            else:
                s.last_chain_id = cur
                s.chain_id = cur
                s.show_toast(f"SELECTED C{cur:02X}", 0.9)
            return

        # Cancella cella con B
        if inp.pressed("B"):
            self._last_a_tap = None
            if s.song_grid[s.song_row][s.active_track] >= 0:
                s.song_grid[s.song_row][s.active_track] = -1
            return

        # Clona o crea Chain libera con X
        if inp.pressed("X"):
            self._last_a_tap = None
            s.clone_or_create_song_cell(s.song_row, s.active_track)
            return

        # Navigazione cursore sulla Song Matrix (senza A né SELECT)
        if not inp.is_held("A") and not inp.is_held("SELECT"):
            if inp.pressed("UP"):
                self._last_a_tap = None
                s.song_row = (s.song_row - 1) % SONG_ROWS
            elif inp.pressed("DOWN"):
                self._last_a_tap = None
                s.song_row = (s.song_row + 1) % SONG_ROWS
            elif inp.pressed("LEFT"):
                self._last_a_tap = None
                s.active_track = (s.active_track - 1) % NUM_TRACKS
            elif inp.pressed("RIGHT"):
                self._last_a_tap = None
                s.active_track = (s.active_track + 1) % NUM_TRACKS

        self._sync_scroll()

    def _sync_scroll(self):
        """Mantiene la finestra visibile allineata alla riga Song attiva."""
        s = self.state
        if s.song_row < self.scroll_row:
            self.scroll_row = s.song_row
        elif s.song_row >= self.scroll_row + self.VISIBLE_ROWS:
            self.scroll_row = s.song_row - self.VISIBLE_ROWS + 1

    def draw(self, screen):
        self._sync_scroll()
        self._draw_song_matrix(screen)
        self._draw_note_monitor(screen)

    def _draw_song_matrix(self, screen):
        s = self.state
        ui = self.ui
        px, py, pw, ph = 6, ROOM_Y + 4, 306, ROOM_H - 8
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.border, (px, py, pw, ph), 1)

        screen.blit(ui.f_md.render("SONG MATRIX", True, ui.accent), (px + 10, py + 7))
        rng_txt = ui.f_xs.render(f"ROW {s.song_row:02X}/1F", True, ui.dim)
        screen.blit(rng_txt, (px + pw - rng_txt.get_width() - 10, py + 9))

        # Intestazione colonne T1..T4
        hy = py + 32
        screen.blit(ui.f_xs.render("RW", True, ui.dim), (px + 10, hy))
        col_w = 62
        col_x0 = px + 44
        for t in range(NUM_TRACKS):
            cx = col_x0 + t * col_w
            is_act = (t == s.active_track)
            col = ui.warn if s.track_muted[t] else (ui.track_colors[t] if is_act else ui.dim)
            tag = f"T{t + 1}{'*' if s.track_muted[t] else ''}"
            screen.blit(ui.f_sm.render(tag, True, col), (cx + 14, hy - 2))

        pygame.draw.line(screen, ui.border, (px + 6, hy + 16), (px + pw - 6, hy + 16))

        # 16 righe visibili
        row_h = 22
        ry0 = hy + 22
        for vis in range(self.VISIBLE_ROWS):
            r = self.scroll_row + vis
            ry = ry0 + vis * row_h
            if vis % 2 == 1:
                pygame.draw.rect(screen, ui.panel_alt, (px + 6, ry, pw - 12, row_h - 1))

            is_cur_row = (r == s.song_row)
            r_col = ui.accent2 if is_cur_row else ui.dim
            screen.blit(ui.f_sm.render(f"{r:02X}", True, r_col), (px + 10, ry + 3))

            for t in range(NUM_TRACKS):
                cx = col_x0 + t * col_w
                cid = s.song_grid[r][t]
                is_cur = (is_cur_row and t == s.active_track)
                is_play = (s.playing and s.play_song_row[t] == r)

                if is_cur:
                    pygame.draw.rect(screen, ui.cursor_bg, (cx + 2, ry + 1, col_w - 6, row_h - 3))
                    pygame.draw.rect(screen, ui.track_colors[t], (cx + 2, ry + 1, col_w - 6, row_h - 3), 1)
                elif is_play:
                    pygame.draw.rect(screen, (24, 42, 28), (cx + 2, ry + 1, col_w - 6, row_h - 3))

                val_str = f"{cid:02X}" if cid >= 0 else "--"
                if is_play:
                    val_col = ui.play
                elif cid >= 0:
                    val_col = ui.track_colors[t] if is_cur else ui.ink
                else:
                    val_col = ui.dim
                screen.blit(ui.f_sm.render(val_str, True, val_col), (cx + 18, ry + 3))
                if is_play:
                    screen.blit(ui.f_xs.render(">", True, ui.play), (cx + 5, ry + 4))

    def _get_static_preview(self, track_idx):
        """Restituisce fino a 14 righe anteprima (note_str, inst_idx) per la riga Song selezionata."""
        s = self.state
        cid = s.song_grid[s.song_row][track_idx]
        if cid < 0:
            return "---", []

        pid = -1
        tsp = 0
        for crow in s.chains[cid]:
            if crow.phrase >= 0:
                pid = crow.phrase
                tsp = crow.transpose
                break
        if pid < 0:
            return f"C{cid:02X}>--", []

        rows = []
        for st in s.phrases[pid][:14]:
            if st.active:
                note = max(0, min(127, st.note + tsp))
                rows.append((note, st.inst, midi_to_str(note)))
            else:
                rows.append(None)
        return f"C{cid:02X}>P{pid:02X}", rows

    def _draw_note_monitor(self, screen):
        s = self.state
        ui = self.ui
        px, py, pw, ph = 318, ROOM_Y + 4, 316, ROOM_H - 8
        pygame.draw.rect(screen, ui.panel, (px, py, pw, ph))
        pygame.draw.rect(screen, ui.border, (px, py, pw, ph), 1)

        mode_lbl = "LIVE WATERFALL" if s.playing else "ROW PREVIEW"
        screen.blit(ui.f_md.render("NOTE MONITOR", True, ui.accent), (px + 10, py + 7))
        m_surf = ui.f_xs.render(mode_lbl, True, ui.play if s.playing else ui.dim)
        screen.blit(m_surf, (px + pw - m_surf.get_width() - 10, py + 9))

        lane_w = 72
        lane_gap = 4
        lane_x0 = px + 8
        lane_y0 = py + 32

        for t in range(NUM_TRACKS):
            lx = lane_x0 + t * (lane_w + lane_gap)
            tcol = ui.track_colors[t]
            pygame.draw.rect(screen, ui.bg, (lx, lane_y0, lane_w, ph - 40))
            pygame.draw.rect(screen, tcol if t == s.active_track else ui.border, (lx, lane_y0, lane_w, ph - 40), 1)

            # Mini VU-meter di traccia in alto alla corsia
            vu_w = int(max(0.0, min(1.0, s.live_vu[t])) * (lane_w - 8))
            pygame.draw.rect(screen, ui.panel_alt, (lx + 4, lane_y0 + 4, lane_w - 8, 5))
            if vu_w > 0:
                pygame.draw.rect(screen, ui.warn if s.track_muted[t] else tcol, (lx + 4, lane_y0 + 4, vu_w, 5))

            if s.playing:
                with self.audio._lock:
                    lbl = s.live_labels[t]
                    events = list(s.waterfall_history[t])
            else:
                lbl, events = self._get_static_preview(t)

            lbl_col = ui.warn if s.track_muted[t] else tcol
            screen.blit(ui.f_xs.render(lbl[:8], True, lbl_col), (lx + 6, lane_y0 + 13))
            pygame.draw.line(screen, ui.border, (lx + 2, lane_y0 + 28), (lx + lane_w - 2, lane_y0 + 28))

            # 14 slot note nella corsia
            slot_y0 = lane_y0 + 34
            slot_h = 23
            for idx in range(14):
                sy = slot_y0 + idx * slot_h
                ev = events[idx] if idx < len(events) else None
                if ev is None:
                    pygame.draw.line(screen, ui.panel, (lx + 8, sy + 10), (lx + lane_w - 8, sy + 10))
                else:
                    _, inst_idx, note_txt = ev
                    bar_col = tcol if not s.track_muted[t] else ui.dim
                    pygame.draw.rect(screen, ui.panel_alt, (lx + 4, sy + 1, lane_w - 8, slot_h - 4))
                    pygame.draw.rect(screen, bar_col, (lx + 4, sy + 1, 3, slot_h - 4))
                    screen.blit(ui.f_xs.render(note_txt, True, ui.ink), (lx + 11, sy + 3))
                    screen.blit(ui.f_xs.render(f"I{inst_idx + 1}", True, bar_col), (lx + 48, sy + 3))
