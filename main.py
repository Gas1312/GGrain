import os
import sys
import pygame

from core_state import ProjectState
from core_input import InputHandler
from core_audio import AudioEngine, init_mixer
from hardware_io import HardwareIOManager
from ui_core import UICore, SplashScreen, SCREEN_W, SCREEN_H

from room_center import RoomCenter
from room_tracker import RoomTracker
from room_system import RoomSystem
from room_inst import RoomInst
from room_osc import RoomOsc
from room_sampler import RoomSampler
from room_master import RoomMaster

CROSS_TRANSITIONS = {
    ("CENTER", "UP"): "UP",
    ("CENTER", "DOWN"): "DOWN",
    ("CENTER", "RIGHT"): "DX",
    ("CENTER", "LEFT"): "SX",
    ("DX", "LEFT"): "CENTER",
    ("DX", "RIGHT"): "DX-DX",
    ("DX-DX", "LEFT"): "DX",
    ("SX", "RIGHT"): "CENTER",
    ("SX", "LEFT"): "SX-SX",
    ("SX-SX", "RIGHT"): "SX",
    ("UP", "DOWN"): "CENTER",
    ("DOWN", "UP"): "CENTER",
}


class GGrainApp:
    """Loop principale a 30 FPS fissi, splash screen iniziale e router a croce."""

    def __init__(self, skip_splash=False):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        init_mixer()
        pygame.init()
        self.screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
        pygame.display.set_caption("GGrain v2.0 - Minimal Restoration")
        pygame.mouse.set_visible(False)

        splash = None if skip_splash else SplashScreen(self.screen)
        if splash:
            splash.step(0.10, "LOADING PROJECT STATE...")

        self.state = ProjectState(base_dir=base_dir)
        if splash:
            splash.step(0.22, "SYNTHESIZING INSTRUMENTS...")

        def _audio_progress(done, total):
            if splash and not splash.skipped:
                pct = 0.22 + 0.56 * (done / float(max(1, total)))
                splash.step(pct, f"PRE-WARM I{done:02d}/{total:02d}...")

        self.audio = AudioEngine(self.state, progress_cb=_audio_progress)
        if splash and not splash.skipped:
            splash.step(0.84, "STARTING HARDWARE IO...")

        self.hw = HardwareIOManager(self.state)
        if splash and not splash.skipped:
            splash.step(0.92, "BUILDING INTERFACE...")

        self.inp = InputHandler()
        self.ui = UICore(self.screen, self.state, self.audio, self.hw)

        self.rooms = {
            "CENTER": RoomCenter(self.state, self.audio, self.ui),
            "DX": RoomTracker(self.state, self.audio, self.ui),
            "UP": RoomSystem(self.state, self.audio, self.ui, self.request_exit),
            "DX-DX": RoomInst(self.state, self.audio, self.ui),
            "SX": RoomSampler(self.state, self.audio, self.ui, self.hw),
            "SX-SX": RoomOsc(self.state, self.audio, self.ui),
            "DOWN": RoomMaster(self.state, self.audio, self.ui),
        }

        if splash:
            for step_i in range(18):
                if splash.skipped:
                    break
                splash.step(0.92 + 0.08 * ((step_i + 1) / 18.0), "READY")

        self.clock = pygame.time.Clock()
        self.running = True

    def request_exit(self):
        self.running = False

    def _handle_global_controls(self):
        s = self.state
        inp = self.inp

        # Uscita pulita a KNULLI OS: SELECT + START oppure SELECT + FN
        if inp.exit_combo_active():
            self.running = False
            return True

        # Mute/Unmute traccia attiva: L3 oppure SELECT + B
        if inp.pressed("L3") or (inp.is_held("SELECT") and inp.pressed("B")):
            t = s.active_track
            s.track_muted[t] = not s.track_muted[t]
            s.show_toast(f"T{t + 1} {'MUTED' if s.track_muted[t] else 'UNMUTED'}", 1.0)
            return True

        # Audition strumento attivo: R3
        if inp.pressed("R3"):
            self.audio.audition(s.active_inst, s.last_note, s.last_vol)
            return True

        # Guida scorciatoie integrata: SELECT + Y
        if inp.is_held("SELECT") and inp.pressed("Y"):
            self.ui.help_open = not self.ui.help_open
            return True

        if self.ui.help_open:
            if inp.pressed("LEFT") or inp.pressed("L1"):
                self.ui.help_page = (self.ui.help_page - 1) % len(self.ui.HELP_PAGES)
            elif inp.pressed("RIGHT") or inp.pressed("R1"):
                self.ui.help_page = (self.ui.help_page + 1) % len(self.ui.HELP_PAGES)
            elif inp.pressed("B") or inp.pressed("X") or inp.pressed("Y") or inp.pressed("A"):
                self.ui.help_open = False
            return True

        # Navigazione relativa della croce: SELECT + D-Pad
        if inp.is_held("SELECT"):
            for d in ("UP", "DOWN", "LEFT", "RIGHT"):
                if inp.pressed(d):
                    nxt = CROSS_TRANSITIONS.get((s.room, d))
                    if nxt:
                        if hasattr(self.rooms[s.room], "cancel_modals"):
                            self.rooms[s.room].cancel_modals()
                        if s.room == "CENTER" and nxt == "DX":
                            s.jump_song_to_tracker()
                        s.room = nxt
                    return True
            return True

        # Trasporto Play/Stop: START (R1+START forza Play SONG; lasciato libero alle modali in UP)
        if inp.pressed("START"):
            if s.room == "UP" and self.rooms["UP"].is_modal_open():
                return False
            if inp.is_held("R1"):
                self.audio.start_playback("SONG")
            elif s.playing:
                self.audio.stop_playback()
            else:
                mode = "ROW" if s.room == "DX" else "SONG"
                self.audio.start_playback(mode)
            return True

        return False

    def run(self):
        while self.running:
            dt = self.clock.tick(30) / 1000.0
            if dt > 0.1:
                dt = 0.033

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.running = False

            self.inp.update(dt)

            if not self.inp.debug_mode:
                consumed = self._handle_global_controls()
                if not consumed and self.running:
                    self.rooms[self.state.room].handle_input(self.inp)

            self.audio.update(dt, self.hw)

            # Rendering 640x480 a 30 FPS
            self.screen.fill(self.ui.bg)
            active_room = self.rooms[self.state.room]
            active_room.draw(self.screen)
            self.ui.draw_top_bar()
            hint = (
                "LR/L1/R1:PAGE  A/B/X/Y:CLOSE  SEL+Y:TOGGLE"
                if self.ui.help_open
                else active_room.hint_text()
            )
            self.ui.draw_bottom_bar(hint)

            if self.ui.help_open:
                self.ui.draw_help_modal()

            if self.inp.debug_mode:
                self.ui.draw_debug_panel(self.inp, self.clock.get_fps())

            pygame.display.flip()

        self.shutdown()

    def shutdown(self):
        """Arresta audio/HW e salva autosave.json per continuità LSDJ all'avvio."""
        self.audio.stop_playback()
        self.state.save_autosave()
        self.audio.shutdown()
        self.hw.shutdown()
        pygame.quit()


if __name__ == "__main__":
    app = GGrainApp()
    app.run()
    sys.exit(0)
