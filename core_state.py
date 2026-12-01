import os
import io
import json
import struct
from collections import deque

NUM_TRACKS = 4
SONG_ROWS = 32
NUM_CHAINS = 128
CHAIN_ROWS = 16
NUM_PHRASES = 128
PHRASE_STEPS = 16
NUM_INSTS = 8

NOTE_NAMES = ("C-", "C#", "D-", "D#", "E-", "F-", "F#", "G-", "G#", "A-", "A#", "B-")

SOURCE_PRESETS = (
    "OSC:KICK",
    "OSC:SNARE",
    "OSC:HAT",
    "OSC:CLAP",
    "OSC:PULSE",
    "OSC:SAW",
    "OSC:TRI",
    "OSC:SUB",
    "OSC:CUSTOM",
)

OSC_WAVES = ("SINE", "TRI", "SAW", "PULSE", "NOISE", "CHIP")
OSC_FM_RATIOS = (0.5, 1.0, 2.0, 3.0, 4.0, 7.0)

INST_FX_CMDS = ("---", "ARP", "VIB", "BND", "PIT", "CUT", "RET", "DLY")
PHRASE_FX_CMDS = ("---", "ARP", "CUT", "RET", "DLY", "PIT")

DEFAULT_INST_SPECS = (
    ("KICK", "OSC:KICK", 0.92, 0.35),
    ("SNARE", "OSC:SNARE", 0.84, 0.30),
    ("HAT", "OSC:HAT", 0.72, 0.16),
    ("CLAP", "OSC:CLAP", 0.78, 0.24),
    ("PULSE", "OSC:PULSE", 0.76, 0.40),
    ("SAW", "OSC:SAW", 0.74, 0.42),
    ("TRI", "OSC:TRI", 0.80, 0.48),
    ("SUB", "OSC:SUB", 0.88, 0.50),
)


def default_osc_params(source_type="OSC:SAW"):
    """Parametri Mini-VST serializzabili in JSON coerenti con lo strumento."""
    wave_map = {
        "OSC:KICK": "SINE",
        "OSC:SNARE": "NOISE",
        "OSC:HAT": "NOISE",
        "OSC:CLAP": "NOISE",
        "OSC:PULSE": "PULSE",
        "OSC:SAW": "SAW",
        "OSC:TRI": "TRI",
        "OSC:SUB": "SINE",
    }
    return {
        "wave": wave_map.get(source_type, "SAW"),
        "pw": 0.50,
        "sub_mix": 0.0,
        "fm_amt": 0.0,
        "fm_ratio": 2.0,
        "attack": 0.002,
        "pitch_env": 18 if source_type == "OSC:KICK" else 0,
        "cutoff": 1.0,
        "drive": 0.0,
    }


def midi_to_str(midi_note):
    """Converte un numero nota MIDI in stringa compatta stile tracker (es. C-4)."""
    if midi_note is None or midi_note < 0:
        return "---"
    n = max(0, min(127, int(midi_note)))
    octave = (n // 12) - 1
    return f"{NOTE_NAMES[n % 12]}{octave}"


class ChainRow:
    """Riga di una Chain: riferimento a Phrase (0..127 o -1) e Transpose (-24..+24)."""

    __slots__ = ("phrase", "transpose")

    def __init__(self, phrase=-1, transpose=0):
        self.phrase = phrase
        self.transpose = transpose

    def copy(self):
        return ChainRow(self.phrase, self.transpose)


class StepData:
    """Singolo step di una Phrase nello spazio globale condiviso."""

    __slots__ = ("active", "note", "inst", "vol", "slice_pos", "fx_cmd", "fx_val")

    def __init__(self, active=False, note=60, inst=0, vol=13, slice_pos=0, fx_cmd="", fx_val=0):
        self.active = active
        self.note = note
        self.inst = inst
        self.vol = vol
        self.slice_pos = slice_pos
        self.fx_cmd = fx_cmd
        self.fx_val = fx_val

    def copy(self):
        return StepData(
            self.active,
            self.note,
            self.inst,
            self.vol,
            self.slice_pos,
            self.fx_cmd,
            self.fx_val,
        )


class InstrumentData:
    """Configurazione di uno degli 8 strumenti condivisi I01..I08."""

    def __init__(self, index, name, source_type, volume=0.85, decay=0.40):
        self.index = index
        self.name = name
        self.source_type = source_type
        self.volume = volume
        self.decay = decay
        self.root_note = 60
        self.pitch_semi = 0
        self.pulse_width = 0.50
        self.sample_path = ""
        self.sample_name = name
        self.start_pos = 0.0
        self.end_pos = 1.0
        self.fx_slots = [
            {"cmd": "---", "val": 0, "enabled": False}
            for _ in range(4)
        ]
        self.osc_params = default_osc_params(source_type)
        self.dirty = True
        self.reload_source = True

    def reset_fx_slots(self):
        self.fx_slots = [
            {"cmd": "---", "val": 0, "enabled": False}
            for _ in range(4)
        ]

    def reset_osc_params(self):
        self.osc_params = default_osc_params("OSC:CUSTOM")


class ProjectState:
    """Stato centrale del progetto e pool globale condiviso stile LSDJ."""

    def __init__(self, base_dir=None):
        self.base_dir = base_dir or os.path.dirname(os.path.abspath(__file__))
        self.samples_dir = os.path.join(self.base_dir, "samples")
        self.projects_dir = os.path.join(self.base_dir, "projects")
        os.makedirs(self.samples_dir, exist_ok=True)
        os.makedirs(self.projects_dir, exist_ok=True)

        # Attributi obbligatori per HardwareIOManager (hardware_io.py)
        self.mic_connected = False
        self.mic_name = "NOT CONNECTED"
        self.mic_recording = False
        self.mic_level = 0.0
        self.midi_connected = False
        self.midi_name = "NOT CONNECTED"
        self.midi_activity = 0.0

        # Pool globale condiviso
        self.song_grid = [[-1 for _ in range(NUM_TRACKS)] for _ in range(SONG_ROWS)]
        self.chains = [[ChainRow() for _ in range(CHAIN_ROWS)] for _ in range(NUM_CHAINS)]
        self.phrases = [[StepData() for _ in range(PHRASE_STEPS)] for _ in range(NUM_PHRASES)]
        self.instruments = []
        self._init_default_instruments()

        # Progetto, tema e mastering offline (Step 5)
        self.project_name = "UNTITLED"
        self.theme_idx = 0
        self.custom_theme = None  # opzionale {"c1_track": [r,g,b], "c2_panel": ..., "c3_ink": ..., "c4_bg": ...}
        self.master_fx = {
            "comp_amt": 0.35,
            "reverb_mix": 0.15,
            "sat_drive": 0.20,
            "export_loops": 2,
        }

        # Trasporto e mixer leggero live
        self.bpm = 124
        self.swing = 50
        self.playing = False
        self.play_mode = "SONG"  # "SONG" o "ROW"
        self.track_muted = [False] * NUM_TRACKS
        self.track_solo = [False] * NUM_TRACKS
        self.track_vol = [0.92] * NUM_TRACKS
        self.master_vol = 0.90

        # Playhead indipendenti per le 4 tracce
        self.play_song_row = [0] * NUM_TRACKS
        self.play_chain_row = [0] * NUM_TRACKS
        self.play_step = [0] * NUM_TRACKS
        self.play_loop_start = [0] * NUM_TRACKS
        self.play_loop_end = [0] * NUM_TRACKS

        # Telemetria live e Note Monitor waterfall
        self.live_vu = [0.0] * NUM_TRACKS
        self.master_vu = 0.0
        self.live_labels = ["---"] * NUM_TRACKS
        self.waterfall_history = [deque(maxlen=18) for _ in range(NUM_TRACKS)]

        # Navigazione a croce e cursori
        self.room = "CENTER"
        self.active_track = 0
        self.song_row = 0
        self.chain_id = 0
        self.chain_row = 0
        self.phrase_id = 0
        self.phrase_step = 0
        self.phrase_col = 0  # 0:NOTE, 1:INST, 2:LEVEL, 3:FX
        self.tracker_pane = "PHRASE"  # "CHAIN" o "PHRASE"
        self.active_inst = 0

        # Ultimi valori usati (tap rapido A)
        self.last_chain_id = 0
        self.last_phrase_id = 0
        self.last_note = 60
        self.last_inst = 0
        self.last_vol = 13

        # Clipboard blocco Phrase (selezione con X)
        self.phrase_clipboard = []

        # Notifica temporanea toast
        self.toast_msg = ""
        self.toast_timer = 0.0

        autosave_exists = os.path.exists(self.autosave_path())
        config_exists = os.path.exists(self.config_path())
        self.load_config()
        if autosave_exists and self.load_autosave():
            pass
        elif not autosave_exists and not config_exists:
            self.load_demo_groove()

    def _init_default_instruments(self):
        self.instruments = [
            InstrumentData(i, name, src, volume=vol, decay=dec)
            for i, (name, src, vol, dec) in enumerate(DEFAULT_INST_SPECS)
        ]

    def show_toast(self, msg, duration=1.6):
        self.toast_msg = msg
        self.toast_timer = duration

    def reset_project(self, load_demo=False):
        """Azzera Song, Chain e Phrase; opzionalmente ricarica il groove demo."""
        self.playing = False
        self.project_name = "DEMO_GROOVE" if load_demo else "UNTITLED"
        self.bpm = 124
        self.swing = 50
        self.master_fx = {
            "comp_amt": 0.35,
            "reverb_mix": 0.15,
            "sat_drive": 0.20,
            "export_loops": 2,
        }
        self.track_muted = [False] * NUM_TRACKS
        self.track_solo = [False] * NUM_TRACKS
        self.track_vol = [0.92] * NUM_TRACKS
        self.master_vol = 0.90
        self.song_grid = [[-1 for _ in range(NUM_TRACKS)] for _ in range(SONG_ROWS)]
        self.chains = [[ChainRow() for _ in range(CHAIN_ROWS)] for _ in range(NUM_CHAINS)]
        self.phrases = [[StepData() for _ in range(PHRASE_STEPS)] for _ in range(NUM_PHRASES)]
        self._init_default_instruments()
        self.play_song_row = [0] * NUM_TRACKS
        self.play_chain_row = [0] * NUM_TRACKS
        self.play_step = [0] * NUM_TRACKS
        self.live_vu = [0.0] * NUM_TRACKS
        self.master_vu = 0.0
        self.live_labels = ["---"] * NUM_TRACKS
        for dq in self.waterfall_history:
            dq.clear()
        self.song_row = 0
        self.chain_id = 0
        self.chain_row = 0
        self.phrase_id = 0
        self.phrase_step = 0
        if load_demo:
            self.load_demo_groove()

    def load_demo_groove(self):
        """Precarica un groove demo a 4 tracce sulla riga 00 per verifica immediata."""
        self.song_grid = [[-1 for _ in range(NUM_TRACKS)] for _ in range(SONG_ROWS)]
        self.chains = [[ChainRow() for _ in range(CHAIN_ROWS)] for _ in range(NUM_CHAINS)]
        self.phrases = [[StepData() for _ in range(PHRASE_STEPS)] for _ in range(NUM_PHRASES)]
        if len(self.instruments) != NUM_INSTS:
            self._init_default_instruments()
        else:
            for inst in self.instruments:
                if not hasattr(inst, "fx_slots") or len(inst.fx_slots) != 4:
                    inst.reset_fx_slots()
                if not hasattr(inst, "osc_params") or not isinstance(inst.osc_params, dict):
                    inst.osc_params = default_osc_params(inst.source_type)

        # Collega T1..T4 su riga 00 alle Chain 00..03 -> Phrase 00..03
        for t in range(NUM_TRACKS):
            self.song_grid[0][t] = t
            self.chains[t][0] = ChainRow(phrase=t, transpose=0)

        # T1: Cassa dritta + Rullante su 4 e 12
        for s in (0, 4, 8, 12):
            self.phrases[0][s] = StepData(True, 60, 0, 15)
        for s in (4, 12):
            self.phrases[0][s] = StepData(True, 60, 1, 13)
        self.phrases[0][14] = StepData(True, 58, 0, 11)

        # T2: Hi-hat sincopato + Clap su 12
        for s in range(0, 16, 2):
            vel = 13 if (s % 4 == 2) else 9
            self.phrases[1][s] = StepData(True, 62 if s % 4 == 2 else 60, 2, vel)
        self.phrases[1][11] = StepData(True, 60, 2, 7)
        self.phrases[1][12] = StepData(True, 60, 3, 14)

        # T3: Linea di basso SUB in Do minore
        bass_notes = {
            0: 36, 2: 36, 3: 39, 6: 36,
            8: 41, 10: 39, 12: 43, 14: 39, 15: 43,
        }
        for s, note in bass_notes.items():
            self.phrases[2][s] = StepData(True, note, 7, 14)

        # T4: Arpeggio PULSE / SAW
        lead_notes = (
            (0, 60, 4, 12), (2, 67, 4, 10), (4, 63, 5, 12), (6, 70, 4, 11),
            (8, 65, 5, 13), (10, 67, 4, 10), (12, 72, 4, 13), (14, 70, 5, 11),
        )
        for s, note, inst, vol in lead_notes:
            self.phrases[3][s] = StepData(True, note, inst, vol)

        self.chain_id = 0
        self.chain_row = 0
        self.phrase_id = 0
        self.phrase_step = 0
        self.live_labels = ["C00>P00", "C01>P01", "C02>P02", "C03>P03"]

    # ------------------------------------------------------------------
    # Pool globale: ricerca slot liberi e clonazione LSDJ-style
    # ------------------------------------------------------------------

    def is_chain_empty(self, cid):
        return all(row.phrase < 0 for row in self.chains[cid])

    def is_phrase_empty(self, pid):
        return all(not step.active for step in self.phrases[pid])

    def find_free_chain(self):
        used_in_song = {
            self.song_grid[r][t]
            for r in range(SONG_ROWS)
            for t in range(NUM_TRACKS)
            if self.song_grid[r][t] >= 0
        }
        for cid in range(NUM_CHAINS):
            if cid not in used_in_song and self.is_chain_empty(cid):
                return cid
        for cid in range(NUM_CHAINS):
            if self.is_chain_empty(cid):
                return cid
        return -1

    def find_free_phrase(self):
        used_in_chains = {
            row.phrase
            for ch in self.chains
            for row in ch
            if row.phrase >= 0
        }
        for pid in range(NUM_PHRASES):
            if pid not in used_in_chains and self.is_phrase_empty(pid):
                return pid
        for pid in range(NUM_PHRASES):
            if self.is_phrase_empty(pid):
                return pid
        return -1

    def create_new_song_cell(self, row, track):
        """Alloca una nuova Chain libera (con Phrase 00 libera) e la assegna alla cella Song."""
        new_cid = self.find_free_chain()
        if new_cid < 0:
            self.show_toast("NO FREE CHAINS")
            return -1

        self.chains[new_cid] = [ChainRow() for _ in range(CHAIN_ROWS)]
        new_pid = self.find_free_phrase()
        if new_pid >= 0:
            self.phrases[new_pid] = [StepData() for _ in range(PHRASE_STEPS)]
            self.chains[new_cid][0].phrase = new_pid
            self.last_phrase_id = new_pid
            self.phrase_id = new_pid
        self.song_grid[row][track] = new_cid
        self.last_chain_id = new_cid
        self.chain_id = new_cid
        self.show_toast(f"NEW CHAIN C{new_cid:02X}")
        return new_cid

    def create_new_chain_phrase(self, cid, crow):
        """Alloca una nuova Phrase libera e la assegna alla riga Chain attiva."""
        new_pid = self.find_free_phrase()
        if new_pid < 0:
            self.show_toast("NO FREE PHRASES")
            return -1

        self.phrases[new_pid] = [StepData() for _ in range(PHRASE_STEPS)]
        self.chains[cid][crow].phrase = new_pid
        self.last_phrase_id = new_pid
        self.phrase_id = new_pid
        self.show_toast(f"NEW PHRASE P{new_pid:02X}")
        return new_pid

    def clone_or_create_song_cell(self, row, track):
        """Clona la Chain puntata o ne alloca una libera se la cella e' vuota."""
        cur_cid = self.song_grid[row][track]
        if cur_cid < 0:
            return self.create_new_song_cell(row, track)

        new_cid = self.find_free_chain()
        if new_cid < 0:
            self.show_toast("NO FREE CHAINS")
            return -1

        for r in range(CHAIN_ROWS):
            self.chains[new_cid][r] = self.chains[cur_cid][r].copy()
        self.show_toast(f"CLONED C{cur_cid:02X} -> C{new_cid:02X}")

        self.song_grid[row][track] = new_cid
        self.last_chain_id = new_cid
        self.chain_id = new_cid
        return new_cid

    def clone_or_create_chain_row(self, cid, crow):
        """Clona la Phrase puntata o ne alloca una libera se la riga e' vuota."""
        cur_pid = self.chains[cid][crow].phrase
        if cur_pid < 0:
            return self.create_new_chain_phrase(cid, crow)

        new_pid = self.find_free_phrase()
        if new_pid < 0:
            self.show_toast("NO FREE PHRASES")
            return -1

        for s in range(PHRASE_STEPS):
            self.phrases[new_pid][s] = self.phrases[cur_pid][s].copy()
        self.show_toast(f"CLONED P{cur_pid:02X} -> P{new_pid:02X}")

        self.chains[cid][crow].phrase = new_pid
        self.last_phrase_id = new_pid
        self.phrase_id = new_pid
        return new_pid

    def jump_song_to_tracker(self):
        """Salto contestuale CENTER -> DX sulla Chain/Phrase della cella Song attiva."""
        cid = self.song_grid[self.song_row][self.active_track]
        if cid >= 0:
            self.chain_id = cid
            self.last_chain_id = cid
            first_row = 0
            found_pid = -1
            for r, crow in enumerate(self.chains[cid]):
                if crow.phrase >= 0:
                    first_row = r
                    found_pid = crow.phrase
                    break
            self.chain_row = first_row
            if found_pid >= 0:
                self.phrase_id = found_pid
                self.last_phrase_id = found_pid
                self.tracker_pane = "PHRASE"
            else:
                self.tracker_pane = "CHAIN"
        else:
            self.tracker_pane = "CHAIN"
        self.phrase_step = 0

    def get_song_contiguous_bounds(self, track, start_row):
        """Trova i limiti del blocco contiguo non vuoto nella Song per il loop LSDJ."""
        if self.song_grid[start_row][track] < 0:
            return start_row, start_row
        top = start_row
        while top > 0 and self.song_grid[top - 1][track] >= 0:
            top -= 1
        bot = start_row
        while bot < SONG_ROWS - 1 and self.song_grid[bot + 1][track] >= 0:
            bot += 1
        return top, bot

    # ------------------------------------------------------------------
    # Serializzazione Progetto JSON (slot_01..slot_08) & Config Tema
    # ------------------------------------------------------------------

    def to_dict(self):
        """Esporta lo stato completo del progetto in formato JSON compatto."""
        chains_out = {}
        for cid in range(NUM_CHAINS):
            if not self.is_chain_empty(cid):
                chains_out[str(cid)] = [[r.phrase, r.transpose] for r in self.chains[cid]]

        phrases_out = {}
        for pid in range(NUM_PHRASES):
            if any(st.active or (st.fx_cmd and st.fx_cmd != "---") for st in self.phrases[pid]):
                phrases_out[str(pid)] = [
                    [1 if st.active else 0, st.note, st.inst, st.vol, st.slice_pos, st.fx_cmd, st.fx_val]
                    for st in self.phrases[pid]
                ]

        insts_out = []
        for inst in self.instruments:
            insts_out.append({
                "name": inst.name,
                "source_type": inst.source_type,
                "volume": inst.volume,
                "decay": inst.decay,
                "root_note": inst.root_note,
                "pitch_semi": inst.pitch_semi,
                "pulse_width": inst.pulse_width,
                "sample_path": inst.sample_path,
                "sample_name": inst.sample_name,
                "start_pos": inst.start_pos,
                "end_pos": inst.end_pos,
                "fx_slots": [dict(sl) for sl in inst.fx_slots],
                "osc_params": dict(inst.osc_params),
            })

        return {
            "version": 2,
            "project_name": (self.project_name or "UNTITLED")[:12],
            "bpm": self.bpm,
            "swing": self.swing,
            "track_vol": list(self.track_vol),
            "track_muted": list(self.track_muted),
            "track_solo": list(self.track_solo),
            "master_vol": self.master_vol,
            "master_fx": dict(self.master_fx),
            "song_grid": [list(row) for row in self.song_grid],
            "chains": chains_out,
            "phrases": phrases_out,
            "instruments": insts_out,
        }

    def from_dict(self, data):
        """Ripristina lo stato del progetto da un dizionario JSON."""
        self.reset_project(load_demo=False)
        name = str(data.get("project_name", "UNTITLED")).strip()[:12]
        self.project_name = name if name else "UNTITLED"
        self.bpm = max(40, min(240, int(data.get("bpm", 124))))
        self.swing = max(50, min(75, int(data.get("swing", 50))))

        tvols = data.get("track_vol", [])
        tmuts = data.get("track_muted", [])
        tsols = data.get("track_solo", [])
        for t in range(NUM_TRACKS):
            if t < len(tvols):
                self.track_vol[t] = max(0.0, min(1.0, float(tvols[t])))
            if t < len(tmuts):
                self.track_muted[t] = bool(tmuts[t])
            if t < len(tsols):
                self.track_solo[t] = bool(tsols[t])

        self.master_vol = max(0.0, min(1.0, float(data.get("master_vol", 0.90))))
        mfx = data.get("master_fx", {})
        if isinstance(mfx, dict):
            self.master_fx["comp_amt"] = max(0.0, min(1.0, float(mfx.get("comp_amt", 0.35))))
            self.master_fx["reverb_mix"] = max(0.0, min(1.0, float(mfx.get("reverb_mix", 0.15))))
            self.master_fx["sat_drive"] = max(0.0, min(1.0, float(mfx.get("sat_drive", 0.20))))
            self.master_fx["export_loops"] = max(1, min(4, int(mfx.get("export_loops", 2))))

        grid = data.get("song_grid", [])
        for r in range(min(SONG_ROWS, len(grid))):
            row = grid[r]
            for t in range(min(NUM_TRACKS, len(row))):
                val = int(row[t])
                self.song_grid[r][t] = val if (-1 <= val < NUM_CHAINS) else -1

        chains_in = data.get("chains", {})
        if isinstance(chains_in, dict):
            for k, rows in chains_in.items():
                cid = int(k)
                if 0 <= cid < NUM_CHAINS:
                    for r in range(min(CHAIN_ROWS, len(rows))):
                        phr, tsp = int(rows[r][0]), int(rows[r][1])
                        self.chains[cid][r] = ChainRow(
                            phr if (-1 <= phr < NUM_PHRASES) else -1,
                            max(-24, min(24, tsp)),
                        )

        phrases_in = data.get("phrases", {})
        if isinstance(phrases_in, dict):
            for k, steps in phrases_in.items():
                pid = int(k)
                if 0 <= pid < NUM_PHRASES:
                    for s_idx in range(min(PHRASE_STEPS, len(steps))):
                        st = steps[s_idx]
                        self.phrases[pid][s_idx] = StepData(
                            active=bool(st[0]),
                            note=max(0, min(127, int(st[1]))),
                            inst=max(0, min(NUM_INSTS - 1, int(st[2]))),
                            vol=max(0, min(15, int(st[3]))),
                            slice_pos=max(0, min(15, int(st[4]))) if len(st) > 4 else 0,
                            fx_cmd=str(st[5]) if len(st) > 5 else "",
                            fx_val=int(st[6]) & 0xFF if len(st) > 6 else 0,
                        )

        insts_in = data.get("instruments", [])
        for i in range(min(NUM_INSTS, len(insts_in))):
            idata = insts_in[i]
            inst = self.instruments[i]
            inst.name = str(idata.get("name", inst.name))[:12]
            inst.source_type = str(idata.get("source_type", inst.source_type))
            inst.volume = max(0.0, min(1.0, float(idata.get("volume", inst.volume))))
            inst.decay = max(0.08, min(0.90, float(idata.get("decay", inst.decay))))
            inst.root_note = max(24, min(96, int(idata.get("root_note", inst.root_note))))
            inst.pitch_semi = max(-24, min(24, int(idata.get("pitch_semi", inst.pitch_semi))))
            inst.pulse_width = max(0.10, min(0.90, float(idata.get("pulse_width", inst.pulse_width))))
            inst.sample_path = self.resolve_sample_path(str(idata.get("sample_path", "")))
            inst.sample_name = str(idata.get("sample_name", inst.name))[:14]
            inst.start_pos = max(0.0, min(0.95, float(idata.get("start_pos", 0.0))))
            inst.end_pos = max(inst.start_pos + 0.02, min(1.0, float(idata.get("end_pos", 1.0))))
            fx_in = idata.get("fx_slots", [])
            for fi in range(min(4, len(fx_in))):
                sl = fx_in[fi]
                inst.fx_slots[fi] = {
                    "cmd": str(sl.get("cmd", "---")),
                    "val": int(sl.get("val", 0)) & 0xFF,
                    "enabled": bool(sl.get("enabled", False)),
                }
            osc_in = idata.get("osc_params", {})
            if isinstance(osc_in, dict):
                base_osc = default_osc_params(inst.source_type)
                base_osc.update(osc_in)
                inst.osc_params = base_osc
            inst.reload_source = True
            inst.dirty = True

    def slot_path(self, slot_idx):
        return os.path.join(self.projects_dir, f"slot_{slot_idx + 1:02d}.json")

    def get_slot_summary(self, slot_idx):
        path = self.slot_path(slot_idx)
        if not os.path.exists(path):
            return "EMPTY"
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return str(data.get("project_name", "SAVED"))[:12] or "SAVED"
        except Exception:
            return "ERR"

    def save_slot(self, slot_idx):
        path = self.slot_path(slot_idx)
        try:
            os.makedirs(self.projects_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.to_dict(), f, separators=(",", ":"))
            return True, path
        except Exception:
            return False, ""

    def load_slot(self, slot_idx):
        path = self.slot_path(slot_idx)
        if not os.path.exists(path):
            return False
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.from_dict(data)
            return True
        except Exception:
            return False

    def config_path(self):
        return os.path.join(self.projects_dir, "config.json")

    def save_config(self):
        try:
            os.makedirs(self.projects_dir, exist_ok=True)
            payload = {"theme_idx": int(self.theme_idx)}
            if isinstance(self.custom_theme, dict):
                payload["custom_theme"] = self.custom_theme
            with open(self.config_path(), "w", encoding="utf-8") as f:
                json.dump(payload, f)
        except Exception:
            pass

    def load_config(self):
        path = self.config_path()
        if not os.path.exists(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.theme_idx = int(data.get("theme_idx", 0)) % 4
            ct = data.get("custom_theme")
            if isinstance(ct, dict) and all(k in ct for k in ("c1_track", "c2_panel", "c3_ink", "c4_bg")):
                self.custom_theme = {
                    k: [max(0, min(255, int(v))) for v in ct[k][:3]]
                    for k in ("c1_track", "c2_panel", "c3_ink", "c4_bg")
                }
            else:
                self.custom_theme = None
        except Exception:
            self.theme_idx = 0
            self.custom_theme = None

    def autosave_path(self):
        return os.path.join(self.projects_dir, "autosave.json")

    def save_autosave(self):
        try:
            os.makedirs(self.projects_dir, exist_ok=True)
            with open(self.autosave_path(), "w", encoding="utf-8") as f:
                json.dump(self.to_dict(), f, separators=(",", ":"))
            return True
        except Exception:
            return False

    def load_autosave(self):
        path = self.autosave_path()
        if not os.path.exists(path):
            return False
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.from_dict(data)
            return True
        except Exception:
            return False

    def resolve_sample_path(self, raw_path):
        """Risolve i percorsi WAV salvati su un altro host (PC <-> R36S) dentro samples/."""
        if not raw_path:
            return ""
        if os.path.exists(raw_path):
            return raw_path
        norm = raw_path.replace("\\", "/")
        low = norm.lower()
        marker = "/samples/"
        if marker in low:
            rel = norm[low.rfind(marker) + len(marker):].lstrip("/")
            cand = os.path.join(self.samples_dir, *rel.split("/"))
            if os.path.exists(cand):
                return cand
        bname = os.path.basename(norm)
        for cand in (
            os.path.join(self.samples_dir, bname),
            os.path.join(self.samples_dir, "mic", bname),
        ):
            if os.path.exists(cand):
                return cand
        return raw_path

    def is_song_empty(self):
        """True solo se la Song Matrix non contiene pattern attivi."""
        return all(
            self.song_grid[r][t] < 0
            for r in range(SONG_ROWS)
            for t in range(NUM_TRACKS)
        )

    @staticmethod
    def _read_vlq(stream):
        val = 0
        for _ in range(4):
            b = stream.read(1)
            if not b:
                return val
            byte = b[0]
            val = (val << 7) | (byte & 0x7F)
            if not (byte & 0x80):
                break
        return val

    def import_midi_to_state(self, filepath, target_track=0, midi_track_idx=None):
        """
        Importa UNA singola traccia/sequenza da file .mid standard (Format 0/1) in Pure Python
        sulla traccia target_track (T1..T4), applicando il BPM rilevato.
        Consentito solo su progetto vuoto (is_song_empty() == True).
        """
        if not self.is_song_empty():
            return False, "RESET PROJECT FIRST"
        if not filepath or not os.path.exists(filepath):
            return False, "MIDI NOT FOUND"

        target_track = max(0, min(NUM_TRACKS - 1, int(target_track)))
        try:
            with open(filepath, "rb") as f:
                raw = f.read()
            stream = io.BytesIO(raw)
            hdr = stream.read(14)
            if len(hdr) < 14 or hdr[:4] != b"MThd":
                return False, "INVALID MIDI HEADER"
            _, _, ntrks, division = struct.unpack(">IHHH", hdr[4:14])
            ppqn = 480 if (division & 0x8000) else max(1, division)

            detected_bpm = None
            tracks_notes = []

            for _ in range(ntrks):
                thdr = stream.read(8)
                if len(thdr) < 8 or thdr[:4] != b"MTrk":
                    break
                tlen = struct.unpack(">I", thdr[4:8])[0]
                tdata = stream.read(tlen)
                ts = io.BytesIO(tdata)
                abs_tick = 0
                running_status = 0
                notes = []

                while ts.tell() < tlen:
                    delta = self._read_vlq(ts)
                    abs_tick += delta
                    b = ts.read(1)
                    if not b:
                        break
                    status = b[0]
                    if status < 0x80:
                        if running_status == 0:
                            break
                        d1 = status
                        status = running_status
                    else:
                        if status < 0xF0:
                            running_status = status
                        d1 = None

                    if status == 0xFF:
                        mt = ts.read(1)
                        if not mt:
                            break
                        mtype = mt[0]
                        mlen = self._read_vlq(ts)
                        mdata = ts.read(mlen)
                        if mtype == 0x51 and len(mdata) == 3 and detected_bpm is None:
                            us = (mdata[0] << 16) | (mdata[1] << 8) | mdata[2]
                            if us > 0:
                                detected_bpm = max(40, min(240, int(round(60000000.0 / us))))
                        elif mtype == 0x2F:
                            break
                    elif status in (0xF0, 0xF7):
                        slen = self._read_vlq(ts)
                        ts.read(slen)
                    else:
                        cmd = status & 0xF0
                        if d1 is None:
                            b1 = ts.read(1)
                            if not b1:
                                break
                            d1 = b1[0]
                        if cmd in (0xC0, 0xD0):
                            pass
                        else:
                            b2 = ts.read(1)
                            if not b2:
                                break
                            d2 = b2[0]
                            if cmd == 0x90 and d2 > 0:
                                notes.append((abs_tick, d1 & 0x7F, d2 & 0x7F))

                if notes:
                    tracks_notes.append(notes)

            if not tracks_notes:
                return False, "NO MIDI NOTES FOUND"

            if midi_track_idx is not None and 0 <= midi_track_idx < len(tracks_notes):
                chosen = tracks_notes[midi_track_idx]
            else:
                chosen = tracks_notes[0]

            ticks_per_16th = ppqn / 4.0
            max_steps = SONG_ROWS * PHRASE_STEPS
            quantized = {}  # (song_row, step) -> (note, vel)
            for abs_tick, note, vel in chosen:
                st_global = int(round(abs_tick / ticks_per_16th))
                if 0 <= st_global < max_steps:
                    r = st_global // PHRASE_STEPS
                    st = st_global % PHRASE_STEPS
                    prev = quantized.get((r, st))
                    if prev is None or vel >= prev[1]:
                        quantized[(r, st)] = (note, vel)

            if not quantized:
                return False, "NO STEPS IN RANGE"

            rows_used = sorted({r for r, _ in quantized})
            inst_for_track = min(NUM_INSTS - 1, max(0, self.active_inst))
            # Default melodico se strumento attivo è percussivo ma note sono melodiche
            if self.instruments[inst_for_track].source_type in ("OSC:KICK", "OSC:SNARE", "OSC:HAT", "OSC:CLAP"):
                inst_for_track = 4  # PULSE

            imported_count = 0
            for r in rows_used:
                cid = self.find_free_chain()
                pid = self.find_free_phrase()
                if cid < 0 or pid < 0:
                    break
                self.song_grid[r][target_track] = cid
                self.chains[cid][0] = ChainRow(phrase=pid, transpose=0)
                for st in range(PHRASE_STEPS):
                    val = quantized.get((r, st))
                    if val is not None:
                        note, vel = val
                        vol15 = max(1, min(15, int(round((vel / 127.0) * 15))))
                        self.phrases[pid][st] = StepData(True, note, inst_for_track, vol15)
                        imported_count += 1

            if detected_bpm is not None:
                self.bpm = detected_bpm

            self.active_track = target_track
            self.song_row = 0
            self.jump_song_to_tracker()
            self.project_name = os.path.splitext(os.path.basename(filepath))[0][:12].upper() or "MIDI_IMP"
            return True, f"IMP T{target_track + 1} ({imported_count}N)"
        except Exception:
            return False, "MIDI PARSE ERROR"
