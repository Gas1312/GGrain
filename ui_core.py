import random
import colorsys
import pygame
from core_state import NUM_TRACKS
from core_audio import SAMPLE_RATE, HAS_AUDIOOP

SCREEN_W = 640
SCREEN_H = 480
TOP_BAR_H = 38
BOT_BAR_H = 22
ROOM_Y = TOP_BAR_H
ROOM_H = SCREEN_H - TOP_BAR_H - BOT_BAR_H  # 420 px

# Palette minimale di default (Crimson Graphite)
BG = (10, 11, 14)
PANEL = (17, 19, 24)
PANEL_ALT = (23, 26, 33)
BORDER = (46, 50, 60)
INK = (230, 232, 236)
DIM = (116, 122, 134)
ACCENT = (255, 84, 54)
ACCENT2 = (255, 168, 48)
WARN = (255, 58, 72)
PLAY = (92, 230, 128)
CURSOR_BG = (52, 28, 26)

# 4 tonalità rosso/arancio ben distinguibili per T1..T4
TRACK_COLORS = (
    (255, 68, 56),   # T1: Crimson Red
    (255, 132, 36),  # T2: Vivid Orange
    (255, 178, 52),  # T3: Amber Gold
    (228, 52, 92),   # T4: Ruby Rose
)

# Temi a 4 colori: (nome, c1_track, c2_panel, c3_ink, c4_bg)
THEMES = (
    ("CRIMSON 4-RED", (255, 68, 56), (17, 19, 24), (230, 232, 236), (10, 11, 14)),
    ("MONO GRAY", (10, 10, 12), (20, 20, 24), (235, 235, 240), (6, 6, 8)),
    ("AMBER CRT", (255, 168, 42), (22, 17, 12), (242, 226, 198), (12, 9, 6)),
    ("CYBER MINT", (0, 215, 168), (17, 22, 27), (224, 236, 236), (10, 13, 17)),
)


def _luma(col):
    return 0.299 * col[0] + 0.587 * col[1] + 0.114 * col[2]


def _clamp_rgb(r, g, b):
    return (
        max(0, min(255, int(round(r)))),
        max(0, min(255, int(round(g)))),
        max(0, min(255, int(round(b)))),
    )


def derive_track_colors(c1_track, c4_bg):
    """Genera 4 tonalità leggibili per T1..T4 dal colore base c1_track."""
    c1 = _clamp_rgb(*c1_track)
    bg_lum = _luma(c4_bg)
    c1_lum = _luma(c1)

    if c1 == (255, 68, 56) and bg_lum < 80:
        return TRACK_COLORS

    # Se c1_track è molto scuro/nero -> 4 grigi/argento ad alto contrasto sullo sfondo
    if max(c1) < 52 or c1_lum < 44:
        if bg_lum < 128:
            return (
                (242, 242, 246),
                (196, 198, 206),
                (150, 152, 162),
                (112, 114, 124),
            )
        return (
            (28, 28, 34),
            (68, 70, 78),
            (108, 110, 120),
            (146, 148, 158),
        )

    h, s, v = colorsys.rgb_to_hsv(c1[0] / 255.0, c1[1] / 255.0, c1[2] / 255.0)
    if s < 0.16:
        # Grigio chiaro/bianco -> 4 gradazioni di luminanza ben distinte
        factors = (1.0, 0.82, 0.66, 0.52) if bg_lum < 128 else (0.28, 0.44, 0.60, 0.76)
        return tuple(_clamp_rgb(245 * f, 246 * f, 250 * f) for f in factors)

    shifts = (
        (0.0, 1.0, 1.0),
        (0.055, 1.05, 0.96),
        (0.095, 0.92, 1.0),
        (-0.045, 0.98, 0.86),
    )
    out = []
    for dh, sm, vm in shifts:
        nh = (h + dh) % 1.0
        ns = max(0.25, min(1.0, s * sm))
        nv = max(0.45, min(1.0, v * vm))
        if bg_lum < 128 and nv < 0.58:
            nv = 0.62
        rr, gg, bb = colorsys.hsv_to_rgb(nh, ns, nv)
        out.append(_clamp_rgb(rr * 255.0, gg * 255.0, bb * 255.0))
    return tuple(out)

# Mappa posizioni della mini-croce nella barra superiore
CROSS_NODES = (
    ("UP", 0, -1, "SYS"),
    ("SX-SX", -2, 0, "OSC"),
    ("SX", -1, 0, "SMP"),
    ("CENTER", 0, 0, "SNG"),
    ("DX", 1, 0, "TRK"),
    ("DX-DX", 2, 0, "INS"),
    ("DOWN", 0, 1, "MST"),
)


class SplashScreen:
    """Splash screen minimale scura con ~45 particelle fisse e barra di caricamento."""

    def __init__(self, screen):
        self.screen = screen
        self.clock = pygame.time.Clock()
        self.skipped = False
        self.f_title = pygame.font.SysFont("dejavusansmono,consolas,monospace", 36, bold=True)
        self.f_sub = pygame.font.SysFont("dejavusansmono,consolas,monospace", 13)
        self.f_xs = pygame.font.SysFont("dejavusansmono,consolas,monospace", 11)

        rng = random.Random(1312)
        palette = (
            (255, 68, 56),
            (255, 132, 36),
            (255, 178, 52),
            (228, 52, 92),
            (66, 70, 82),
        )
        self.particles = [
            [
                rng.uniform(0, SCREEN_W),
                rng.uniform(0, SCREEN_H),
                rng.uniform(-22.0, 22.0),
                rng.uniform(-14.0, -4.0),
                rng.choice((2, 2, 3, 4)),
                palette[rng.randrange(len(palette))],
            ]
            for _ in range(45)
        ]

    def _poll_skip(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.skipped = True
            elif event.type == pygame.KEYDOWN and event.key in (
                pygame.K_RETURN, pygame.K_z, pygame.K_x, pygame.K_SPACE, pygame.K_ESCAPE
            ):
                self.skipped = True
            elif event.type == pygame.JOYBUTTONDOWN and event.button in (0, 1, 13):
                self.skipped = True

    def step(self, progress, status_text="LOADING..."):
        self._poll_skip()
        dt = self.clock.tick(30) / 1000.0
        if dt > 0.1:
            dt = 0.033

        self.screen.fill(BG)
        for p in self.particles:
            p[0] = (p[0] + p[2] * dt) % SCREEN_W
            p[1] = (p[1] + p[3] * dt) % SCREEN_H
            pygame.draw.rect(self.screen, p[5], (int(p[0]), int(p[1]), p[4], p[4]))

        # Titolo minimale + barra di caricamento 1px
        title_s = self.f_title.render("GGrain", True, ACCENT)
        sub_s = self.f_sub.render("v2.0  //  R36S TRACKER WORKSTATION", True, DIM)
        self.screen.blit(title_s, ((SCREEN_W - title_s.get_width()) // 2, 168))
        self.screen.blit(sub_s, ((SCREEN_W - sub_s.get_width()) // 2, 214))

        bx, by, bw, bh = 160, 266, 320, 14
        pygame.draw.rect(self.screen, PANEL, (bx, by, bw, bh))
        pygame.draw.rect(self.screen, BORDER, (bx, by, bw, bh), 1)
        fill_w = int(max(0.0, min(1.0, progress)) * (bw - 4))
        if fill_w > 0:
            pygame.draw.rect(self.screen, ACCENT, (bx + 2, by + 2, fill_w, bh - 4))

        st_s = self.f_xs.render(status_text, True, INK)
        sk_s = self.f_xs.render("START / A / B TO SKIP", True, DIM)
        self.screen.blit(st_s, ((SCREEN_W - st_s.get_width()) // 2, by + 22))
        self.screen.blit(sk_s, ((SCREEN_W - sk_s.get_width()) // 2, SCREEN_H - 34))
        pygame.display.flip()


class UICore:
    """Gestisce font, temi, barra superiore a croce, barra inferiore, toast e Debug."""

    def __init__(self, screen, state, audio, hw):
        self.screen = screen
        self.state = state
        self.audio = audio
        self.hw = hw

        self.f_xs = pygame.font.SysFont("dejavusansmono,consolas,monospace", 11)
        self.f_sm = pygame.font.SysFont("dejavusansmono,consolas,monospace", 13)
        self.f_md = pygame.font.SysFont("dejavusansmono,consolas,monospace", 15, bold=True)
        self.f_lg = pygame.font.SysFont("dejavusansmono,consolas,monospace", 20, bold=True)

        # Overlay semitrasparente pre-renderizzato UNA SOLA VOLTA in __init__
        self.modal_overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        self.modal_overlay.fill((8, 9, 12, 220))
        self.help_open = False
        self.help_page = 0

        self.track_colors = TRACK_COLORS
        self.theme_name = THEMES[0][0]
        self.bg = BG
        self.panel = PANEL
        self.panel_alt = PANEL_ALT
        self.border = BORDER
        self.ink = INK
        self.dim = DIM
        self.accent = ACCENT
        self.accent2 = ACCENT2
        self.warn = WARN
        self.play = PLAY
        self.cursor_bg = CURSOR_BG
        self.active_4colors = THEMES[0][1:]
        self.apply_theme(self.state.theme_idx, custom_theme=self.state.custom_theme)

    def apply_theme(self, theme_idx, custom_theme=None):
        """Applica un tema a 4 colori (c1_track, c2_panel, c3_ink, c4_bg) e deriva T1..T4."""
        idx = int(theme_idx) % len(THEMES)
        self.state.theme_idx = idx
        if isinstance(custom_theme, dict):
            self.theme_name = "CUSTOM 4-COL"
            c1 = tuple(custom_theme["c1_track"])
            c2 = tuple(custom_theme["c2_panel"])
            c3 = tuple(custom_theme["c3_ink"])
            c4 = tuple(custom_theme["c4_bg"])
        else:
            name, c1, c2, c3, c4 = THEMES[idx]
            self.theme_name = name

        self.active_4colors = (c1, c2, c3, c4)
        self.bg = c4
        self.panel = c2
        self.panel_alt = _clamp_rgb(c2[0] + 7, c2[1] + 8, c2[2] + 10)
        self.border = _clamp_rgb(c2[0] + 28, c2[1] + 30, c2[2] + 35)
        self.ink = c3
        self.dim = _clamp_rgb(
            c4[0] + (c3[0] - c4[0]) * 0.48,
            c4[1] + (c3[1] - c4[1]) * 0.48,
            c4[2] + (c3[2] - c4[2]) * 0.48,
        )
        self.track_colors = derive_track_colors(c1, c4)
        self.accent = self.track_colors[0]
        self.accent2 = self.track_colors[2]
        self.cursor_bg = _clamp_rgb(
            c2[0] * 0.78 + self.accent[0] * 0.22,
            c2[1] * 0.78 + self.accent[1] * 0.22,
            c2[2] * 0.78 + self.accent[2] * 0.22,
        )

    def draw_top_bar(self):
        s = self.state
        pygame.draw.rect(self.screen, self.panel, (0, 0, SCREEN_W, TOP_BAR_H))
        pygame.draw.line(self.screen, self.border, (0, TOP_BAR_H - 1), (SCREEN_W, TOP_BAR_H - 1))

        # Sinistra: Titolo, Stato Play, BPM, Traccia
        title = self.f_md.render("GGrain v2", True, self.accent)
        self.screen.blit(title, (8, 4))

        if s.playing:
            mode_txt = f"PLAY:{s.play_mode}"
            mode_col = self.play
        else:
            mode_txt = "STOP"
            mode_col = self.dim
        self.screen.blit(self.f_xs.render(mode_txt, True, mode_col), (8, 21))

        bpm_txt = self.f_sm.render(f"BPM:{s.bpm:03d}", True, self.ink)
        self.screen.blit(bpm_txt, (104, 5))

        tx = 104
        for t in range(NUM_TRACKS):
            is_act = (t == s.active_track)
            if s.track_muted[t]:
                col = self.warn
            elif is_act:
                col = self.track_colors[t]
            else:
                col = self.dim
            bg = self.panel_alt if is_act else self.panel
            pygame.draw.rect(self.screen, bg, (tx, 21, 22, 13))
            if is_act:
                pygame.draw.rect(self.screen, col, (tx, 21, 22, 13), 1)
            lbl = self.f_xs.render(f"T{t + 1}", True, col)
            self.screen.blit(lbl, (tx + 4, 21))
            tx += 25

        # Centro: Mini-mappa a croce (x=220..445), centrata verticalmente in 0..38 px
        cx_center = 328
        cy_center = 19
        for room_id, dx, dy, short in CROSS_NODES:
            nx = cx_center + dx * 34
            ny = cy_center + dy * 11
            is_cur = (s.room == room_id)
            w, h = 30, 10
            rx = nx - w // 2
            ry = ny - h // 2
            if is_cur:
                fill = self.accent
                txt_col = self.bg
            else:
                fill = self.panel_alt
                txt_col = self.ink
            pygame.draw.rect(self.screen, fill, (rx, ry, w, h))
            pygame.draw.rect(self.screen, self.border, (rx, ry, w, h), 1)
            t_surf = self.f_xs.render(short, True, txt_col)
            ty = max(0, ry + (h - t_surf.get_height()) // 2)
            self.screen.blit(t_surf, (rx + (w - t_surf.get_width()) // 2, ty))

        # Destra: VU-meter Master, Mic/MIDI e Batteria
        vu_x, vu_y, vu_w, vu_h = 468, 7, 74, 8
        pygame.draw.rect(self.screen, self.bg, (vu_x, vu_y, vu_w, vu_h))
        pygame.draw.rect(self.screen, self.border, (vu_x, vu_y, vu_w, vu_h), 1)
        fill_w = int(max(0.0, min(1.0, s.master_vu)) * (vu_w - 2))
        if fill_w > 0:
            vu_col = self.warn if s.master_vu > 0.88 else self.accent
            pygame.draw.rect(self.screen, vu_col, (vu_x + 1, vu_y + 1, fill_w, vu_h - 2))

        mic_col = self.play if s.mic_connected else self.dim
        midi_col = self.accent2 if s.midi_activity > 0.1 else (self.accent if s.midi_connected else self.dim)
        self.screen.blit(self.f_xs.render("MIC", True, mic_col), (468, 20))
        self.screen.blit(self.f_xs.render("MID", True, midi_col), (498, 20))

        bat = self.hw.battery_pct
        chg = "+" if self.hw.battery_charging else ""
        bat_col = self.warn if bat <= 15 else (self.play if self.hw.battery_charging else self.ink)
        bat_surf = self.f_sm.render(f"BAT {bat:3d}%{chg}", True, bat_col)
        self.screen.blit(bat_surf, (SCREEN_W - bat_surf.get_width() - 8, 10))

    def draw_bottom_bar(self, hint_text):
        s = self.state
        y = SCREEN_H - BOT_BAR_H
        pygame.draw.rect(self.screen, self.panel, (0, y, SCREEN_W, BOT_BAR_H))
        pygame.draw.line(self.screen, self.border, (0, y), (SCREEN_W, y))

        hint_surf = self.f_xs.render(hint_text, True, self.dim)
        self.screen.blit(hint_surf, (8, y + 4))

        if s.toast_timer > 0.0 and s.toast_msg:
            t_surf = self.f_xs.render(s.toast_msg, True, self.bg)
            pw = t_surf.get_width() + 14
            px = SCREEN_W - pw - 6
            pygame.draw.rect(self.screen, self.accent2, (px, y + 2, pw, BOT_BAR_H - 4))
            self.screen.blit(t_surf, (px + 7, y + 4))

    HELP_PAGES = (
        (
            "GLOBAL & SEQUENCER SHORTCUTS (1/2)",
            (
                ("SELECT + D-PAD", "Cross-map navigation (UP:SYS  DN:MST  R:TRK/INS  L:SMP/OSC)"),
                ("SELECT + Y", "Open / close this Shortcuts Guide from any screen"),
                ("START / R1+START", "Play/Stop (SONG from Center, ROW from Tracker; R1 forces SONG)"),
                ("L3 or SELECT + B", "Mute / Unmute active track (T1..T4)"),
                ("R3", "Audition active instrument (I01..I08)"),
                ("L2 + R2 + SEL / F12", "Toggle R36S Hardware Diagnostics & Telemetry"),
                ("SELECT + START/FN", "Save autosave.json & safe exit to KNULLI OS"),
                ("SONG (CENTER)", "A:Assign  AA:New Chain  A+UD:Chain  B:Clear  X:Clone  L1/R1:Track"),
                ("TRACKER (DX)", "L2/R2:Row/Chain  AA:New Phr  Y:Pane  A+DIR:Edit  X(hold):Block"),
            ),
        ),
        (
            "INSTRUMENTS, SAMPLER, SYSTEM & MASTER (2/2)",
            (
                ("INST (DX-DX)", "A(row0):OSC/SMP  A+LR:WAV/Preset  B:Scan WAV  Y:FX Tiles  X:Test"),
                ("OSC (SX-SX)", "A+DIR:Edit Synth (L1:Coarse)  Y:Save WAV  B:Reset  X:Test"),
                ("SAMPLER (SX)", "A+LR:Trim Start/End  A(row2):Normalize  A(row3):Auto-Trim"),
                ("SAMPLER MIC/WAV", "X:USB Mic Rec  Y:Auto-Trim+Norm  LR:WAV Browser (A:Load)"),
                ("SYSTEM (UP)", "BPM/Swing  Slot Save/Load/Rename  4-Color Theme  Demo/Reset"),
                ("MASTER (DOWN)", "LR/L1:Mixer/Master  A+UD:Fader  X:Mute  Y:Solo"),
                ("EXPORT / MIDI", "A:Export WAV / Export MIDI  Import MIDI (T1..T4 on empty Song)"),
                ("PC KEYS (TEST)", "Arrows:D-Pad  Z:A  X:B  A:X  S:Y  Q/W:L1/R1  1/2:L2/R2"),
                ("PC KEYS (EXTRA)", "RShift/Bksp:SELECT   Enter:START   F12:Diagnostics"),
            ),
        ),
    )

    def draw_help_modal(self):
        """Guida scorciatoie integrata (SELECT + Y oppure SYSTEM -> SHORTCUTS GUIDE)."""
        self.screen.blit(self.modal_overlay, (0, 0))
        bx, by, bw, bh = 24, 28, SCREEN_W - 48, SCREEN_H - 56
        pygame.draw.rect(self.screen, self.panel, (bx, by, bw, bh))
        pygame.draw.rect(self.screen, self.accent, (bx, by, bw, bh), 1)

        page_idx = self.help_page % len(self.HELP_PAGES)
        title, rows = self.HELP_PAGES[page_idx]
        self.screen.blit(self.f_md.render(title, True, self.accent), (bx + 14, by + 10))
        pg_hint = self.f_xs.render("LR/L1/R1:PAGE  B/X/Y:CLOSE", True, self.dim)
        self.screen.blit(pg_hint, (bx + bw - pg_hint.get_width() - 14, by + 13))
        pygame.draw.line(self.screen, self.border, (bx + 10, by + 34), (bx + bw - 10, by + 34))

        ry = by + 44
        row_h = 38
        for idx, (combo, desc) in enumerate(rows):
            bg = self.panel_alt if (idx % 2 == 0) else self.bg
            pygame.draw.rect(self.screen, bg, (bx + 12, ry, bw - 24, row_h - 4))
            self.screen.blit(self.f_xs.render(combo, True, self.accent2), (bx + 18, ry + 3))
            self.screen.blit(self.f_xs.render(desc[:78], True, self.ink), (bx + 18, ry + 18))
            ry += row_h

        foot = self.f_xs.render("GGrain v2.0 - KNULLI / R36S Quick Reference", True, self.dim)
        self.screen.blit(foot, (bx + 14, by + bh - 20))

    def draw_block_menu(self, cursor_idx, has_clipboard):
        """Mini-menu stile LSDJ per COPY / PASTE / CLEAR / CANCEL in Phrase."""
        items = ("COPY", "PASTE", "CLEAR", "CANCEL")
        mx, my, mw, mh = 240, 168, 160, 118
        pygame.draw.rect(self.screen, self.panel, (mx, my, mw, mh))
        pygame.draw.rect(self.screen, self.accent2, (mx, my, mw, mh), 1)
        hdr = self.f_xs.render("BLOCK ACTION", True, self.accent2)
        self.screen.blit(hdr, (mx + 12, my + 8))

        for i, label in enumerate(items):
            iy = my + 28 + i * 21
            is_sel = (i == cursor_idx)
            if is_sel:
                pygame.draw.rect(self.screen, self.cursor_bg, (mx + 8, iy - 1, mw - 16, 18))
            col = self.dim if (label == "PASTE" and not has_clipboard) else (self.accent if is_sel else self.ink)
            prefix = "> " if is_sel else "  "
            self.screen.blit(self.f_sm.render(prefix + label, True, col), (mx + 14, iy))

    def draw_debug_panel(self, inp, fps):
        """Pannello diagnostico gamepad & telemetria (L2+R2+SELECT o F12)."""
        self.screen.blit(self.modal_overlay, (0, 0))
        bx, by, bw, bh = 36, 36, SCREEN_W - 72, SCREEN_H - 72
        pygame.draw.rect(self.screen, self.panel, (bx, by, bw, bh))
        pygame.draw.rect(self.screen, self.accent, (bx, by, bw, bh), 1)

        self.screen.blit(self.f_md.render("R36S DIAGNOSTICS & TELEMETRY", True, self.accent), (bx + 14, by + 12))
        self.screen.blit(self.f_xs.render("L2+R2+SELECT or F12 to close", True, self.dim), (bx + 360, by + 15))

        telem = self.hw.get_debug_telemetry()
        raw_str = ",".join(str(b) for b in sorted(inp.raw_buttons_held)) or "NONE"
        held_str = " ".join(sorted(inp.held)) or "NONE"

        lines = [
            f"FPS: {fps:5.1f} / 30.0   AUDIO: {SAMPLE_RATE} Hz  audioop={HAS_AUDIOOP}",
            f"MIXER: {'OK' if self.audio.mixer_ok else 'ERR'}   ROOM: {self.state.room}",
            f"JOYSTICK: {inp.joy_name[:42]}",
            f"RAW BTNS: {raw_str}",
            f"LOGICAL HELD: {held_str}",
            f"STICK L: ({inp.lx:+.2f}, {inp.ly:+.2f})   STICK R: ({inp.rx:+.2f}, {inp.ry:+.2f})",
            f"MIC: {telem['mic_card']} | {telem['mic_name']} | LVL {telem['mic_lvl']}",
            f"MIDI: {telem['midi_dev']} ({self.state.midi_name})   BAT: {telem['bat']}",
            f"PLAYHEADS S:{self.state.play_song_row} C:{self.state.play_chain_row} P:{self.state.play_step}",
            f"ACTIVE: T{self.state.active_track + 1} ROW:{self.state.song_row:02X} C:{self.state.chain_id:02X} P:{self.state.phrase_id:02X}",
        ]

        ly = by + 46
        for line in lines:
            self.screen.blit(self.f_sm.render(line, True, self.ink), (bx + 16, ly))
            ly += 26
