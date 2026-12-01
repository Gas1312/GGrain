import os
import io
import math
import time
import wave
import array
import struct
import random
import threading
import pygame

try:
    import audioop
    HAS_AUDIOOP = True
except ImportError:
    HAS_AUDIOOP = False

from core_state import NUM_TRACKS, SONG_ROWS, CHAIN_ROWS, PHRASE_STEPS, midi_to_str

SAMPLE_RATE = 22050
TICKS_PER_STEP = 6
C4_FREQ = 261.625565


def init_mixer():
    """Inizializza pygame.mixer a 22050 Hz stereo 16-bit con buffer a bassa latenza (256)."""
    pygame.mixer.pre_init(frequency=SAMPLE_RATE, size=-16, channels=2, buffer=256)


def load_wav_ableton_safe(filepath):
    """
    Legge WAV esportati da Ableton Live o qualsiasi DAW (Pure Python, zero NumPy):
    - Ignora chunk extra (bext, iXML, cue, LIST, smpl, JUNK, FLLR)
    - Supporta 8/16/24-bit PCM (fmt=1), 32-bit IEEE Float (fmt=3) e WAVE_FORMAT_EXTENSIBLE (0xFFFE)
    - Ritorna (samples_float_list, source_sample_rate)
    """
    if not filepath or not os.path.exists(filepath):
        return [], SAMPLE_RATE
    try:
        with open(filepath, "rb") as f:
            riff = f.read(12)
            if len(riff) < 12 or riff[:4] != b"RIFF" or riff[8:12] != b"WAVE":
                return [], SAMPLE_RATE

            audio_fmt = 1
            channels = 1
            file_sr = SAMPLE_RATE
            sample_width = 2
            raw_data = b""

            while True:
                header = f.read(8)
                if len(header) < 8:
                    break
                chunk_id = header[:4]
                chunk_size = struct.unpack("<I", header[4:8])[0]

                if chunk_id == b"fmt ":
                    fmt_data = f.read(chunk_size)
                    audio_fmt, channels, file_sr, _, _, bits = struct.unpack("<HHIIHH", fmt_data[:16])
                    sample_width = max(1, bits // 8)
                    if audio_fmt == 0xFFFE and len(fmt_data) >= 26:
                        audio_fmt = struct.unpack("<H", fmt_data[24:26])[0]
                elif chunk_id == b"data":
                    raw_data = f.read(chunk_size)
                else:
                    f.seek(chunk_size, 1)

                if chunk_size % 2 == 1:
                    f.seek(1, 1)

        if not raw_data:
            return [], file_sr

        samples = []
        step = channels * sample_width
        for i in range(0, len(raw_data) - step + 1, step):
            acc = 0.0
            for ch in range(channels):
                off = i + ch * sample_width
                if audio_fmt == 3 and sample_width == 4:
                    v = struct.unpack_from("<f", raw_data, off)[0]
                elif sample_width == 2:
                    v = struct.unpack_from("<h", raw_data, off)[0] / 32768.0
                elif sample_width == 3:
                    b0, b1, b2 = raw_data[off], raw_data[off + 1], raw_data[off + 2]
                    v_int = b0 | (b1 << 8) | (b2 << 16)
                    if v_int & 0x800000:
                        v_int -= 0x1000000
                    v = v_int / 8388608.0
                elif sample_width == 4:
                    v = struct.unpack_from("<i", raw_data, off)[0] / 2147483648.0
                else:
                    v = (raw_data[off] - 128) / 128.0
                acc += max(-1.0, min(1.0, v))
            samples.append(acc / channels)
        return samples, file_sr
    except Exception:
        return [], SAMPLE_RATE


def _mono_floats_to_stereo_sound(samples, gain=1.0):
    """Converte campioni float [-1, 1] in pygame.mixer.Sound stereo 16-bit senza NumPy."""
    if not samples:
        return pygame.mixer.Sound(buffer=b"\x00\x00\x00\x00")

    mono = array.array("h")
    scale = 31000.0 * gain
    for x in samples:
        v = int(x * scale)
        if v > 32767:
            v = 32767
        elif v < -32767:
            v = -32767
        mono.append(v)

    raw_mono = mono.tobytes()
    if HAS_AUDIOOP:
        stereo_bytes = audioop.tostereo(raw_mono, 2, 1.0, 1.0)
    else:
        # Fallback pure Python tramite array slicing
        stereo = array.array("h", [0]) * (len(mono) * 2)
        stereo[0::2] = mono
        stereo[1::2] = mono
        stereo_bytes = stereo.tobytes()

    return pygame.mixer.Sound(buffer=stereo_bytes)


def save_wav_mono_16bit(filepath, samples, sample_rate=SAMPLE_RATE):
    """Esporta campioni float [-1.0, 1.0] come WAV mono 16-bit PCM standard."""
    if not filepath or not samples:
        return False
    try:
        parent = os.path.dirname(filepath)
        if parent:
            os.makedirs(parent, exist_ok=True)
        pcm = array.array("h")
        for x in samples:
            v = int(x * 32000.0)
            if v > 32767:
                v = 32767
            elif v < -32767:
                v = -32767
            pcm.append(v)
        with wave.open(filepath, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(int(sample_rate))
            wf.writeframes(pcm.tobytes())
        return True
    except Exception:
        return False


def auto_trim_samples(samples, threshold=0.015):
    """Rimuove silenzio iniziale e finale in pure Python mantenendo margine anti-click."""
    n = len(samples)
    if n <= 128:
        return list(samples)

    start_idx = 0
    for i, v in enumerate(samples):
        if abs(v) >= threshold:
            start_idx = max(0, i - 32)
            break
    else:
        return list(samples[:min(n, 256)])

    end_idx = n
    for i in range(n - 1, start_idx, -1):
        if abs(samples[i]) >= threshold:
            end_idx = min(n, i + 64)
            break

    if end_idx - start_idx < 128:
        end_idx = min(n, start_idx + 128)
        if end_idx - start_idx < 128:
            start_idx = max(0, end_idx - 128)

    trimmed = list(samples[start_idx:end_idx])
    m = len(trimmed)
    fi = min(32, m)
    for i in range(fi):
        trimmed[i] *= i / float(fi)
    fo = min(32, m)
    for i in range(fo):
        trimmed[m - 1 - i] *= i / float(fo)
    return trimmed


def normalize_samples(samples, target_peak=0.95):
    """Normalizza il picco al livello target senza clipping."""
    if not samples:
        return []
    pk = 0.0
    for v in samples:
        a = -v if v < 0.0 else v
        if a > pk:
            pk = a
    if pk <= 1e-6:
        return list(samples)
    gain = float(target_peak) / pk
    out = []
    for v in samples:
        x = v * gain
        if x > 1.0:
            x = 1.0
        elif x < -1.0:
            x = -1.0
        out.append(x)
    return out


class CachedInstrument:
    """Pre-sintetizza in RAM la forma d'onda base e mantiene una cache Sound per semitono."""

    def __init__(self, inst_data):
        self.raw_samples = []
        self.source_sr = SAMPLE_RATE
        self.cache = {}
        self.load_source(inst_data)

    def ensure_fresh(self, inst_data):
        """Aggiorna buffer base e/o cache solo quando necessario (mai per frame)."""
        if inst_data.reload_source:
            self.load_source(inst_data)
        elif inst_data.dirty:
            self.cache.clear()
            inst_data.dirty = False
            self.get_sound(inst_data, semitone_offset=0, slice_pos=0)

    def prepare_source(self, inst_data):
        """Sintetizza/carica raw_samples (con taglio start/end WAV) e nota radice senza mutare self."""
        src_type = inst_data.source_type
        new_sr = SAMPLE_RATE
        if src_type == "WAV" and inst_data.sample_path and os.path.exists(inst_data.sample_path):
            loaded, sr = load_wav_ableton_safe(inst_data.sample_path)
            if loaded:
                total = len(loaded)
                sp = max(0.0, min(0.95, float(getattr(inst_data, "start_pos", 0.0))))
                ep = max(sp + 0.02, min(1.0, float(getattr(inst_data, "end_pos", 1.0))))
                if total > 64:
                    i0 = max(0, min(total - 64, int(sp * total)))
                    i1 = max(i0 + 64, min(total, int(ep * total)))
                else:
                    i0, i1 = 0, total
                sliced = list(loaded[i0:i1])
                m = len(sliced)
                fi = min(32, m)
                for i in range(fi):
                    sliced[i] *= i / float(fi)
                fo = min(32, m)
                for i in range(fo):
                    sliced[m - 1 - i] *= i / float(fo)
                new_raw = sliced
                new_sr = sr
            else:
                new_raw = self._synthesize_osc(inst_data, "OSC:SUB")
        else:
            new_raw = self._synthesize_osc(inst_data, src_type)

        root_semi = max(-36, min(36, int(inst_data.pitch_semi)))
        root_snd = self._render_transposed_from(new_raw, new_sr, inst_data, root_semi, slice_pos=0)
        return new_raw, new_sr, root_semi, root_snd

    def load_source(self, inst_data):
        new_raw, new_sr, root_semi, root_snd = self.prepare_source(inst_data)
        self.raw_samples = new_raw
        self.source_sr = new_sr
        self.cache = {(root_semi, 0): root_snd}
        inst_data.reload_source = False
        inst_data.dirty = False

    def _get_bake_fx_params(self, inst_data):
        """Estrae i parametri VIB e BND dai tasselli attivi dello strumento."""
        vib_freq = 0.0
        vib_depth = 0.0
        bnd_semis = 0.0
        for slot in getattr(inst_data, "fx_slots", ()):
            if not slot.get("enabled"):
                continue
            cmd = slot.get("cmd", "---")
            val = int(slot.get("val", 0)) & 0xFF
            if cmd == "VIB":
                spd = (val >> 4) & 0x0F
                dep = val & 0x0F
                vib_freq = 3.0 + spd * 1.1
                vib_depth = (dep / 15.0) * 1.8
            elif cmd == "BND":
                sval = (val - 256) if val >= 128 else val
                bnd_semis += max(-24.0, min(24.0, (sval / 64.0) * 12.0))
        bnd_semis = max(-24.0, min(24.0, bnd_semis))
        return vib_freq, vib_depth, bnd_semis

    def _synthesize_osc(self, inst_data, osc_type=None):
        """Pre-sintetizza un buffer calibrato su C4 applicando decay, VIB e BND offline."""
        osc_type = osc_type or inst_data.source_type
        rng = random.Random(1312)
        dur = max(0.08, min(0.90, float(getattr(inst_data, "decay", 0.36))))
        n = max(128, int(SAMPLE_RATE * dur))
        dt_s = 1.0 / SAMPLE_RATE
        vib_freq, vib_depth, bnd_semis = self._get_bake_fx_params(inst_data)

        if osc_type == "OSC:CUSTOM":
            return self._synthesize_custom_osc(
                inst_data, dur, n, dt_s, vib_freq, vib_depth, bnd_semis, rng
            )

        out = [0.0] * n
        lp = 0.0
        phase = 0.0

        has_mod = (vib_depth > 0.0) or (abs(bnd_semis) > 0.01)
        pw = max(0.10, min(0.90, float(getattr(inst_data, "pulse_width", 0.35))))
        inv_n = 1.0 / float(n)
        env = 1.0
        env_mult = math.exp(-dt_s * (3.6 / dur))

        kick_env = 1.0
        kick_env_mult = math.exp(-dt_s * (4.2 / dur))
        kick_sweep = 1.0
        kick_sweep_mult = math.exp(-dt_s * 40.0)

        snare_tone_env = 1.0
        snare_tone_mult = math.exp(-dt_s * (5.5 / dur))
        snare_noise_env = 1.0
        snare_noise_mult = math.exp(-dt_s * (4.0 / dur))

        hat_env = 1.0
        hat_env_mult = math.exp(-dt_s * (6.8 / dur))

        clap_env = 1.0
        clap_env_mult = math.exp(-dt_s * (4.2 / dur))
        c1 = int(0.012 * SAMPLE_RATE)
        c2 = int(0.018 * SAMPLE_RATE)
        c3 = int(0.030 * SAMPLE_RATE)
        c4 = int(0.036 * SAMPLE_RATE)
        c5 = int(0.052 * SAMPLE_RATE)

        pitch_mult = 1.0
        two_pi_vib = 2.0 * math.pi * vib_freq * dt_s
        two_pi = 2.0 * math.pi

        for i in range(n):
            if has_mod and (i & 31) == 0:
                semi_mod = bnd_semis * (i * inv_n)
                if vib_depth > 0.0:
                    semi_mod += math.sin(two_pi_vib * i) * vib_depth
                pitch_mult = 2.0 ** (semi_mod / 12.0)

            if osc_type == "OSC:KICK":
                base_f = 44.0 + 150.0 * kick_sweep
                phase = (phase + (base_f * pitch_mult) * dt_s) % 1.0
                out[i] = math.tanh(math.sin(two_pi * phase) * kick_env * 1.45)
                kick_env *= kick_env_mult
                kick_sweep *= kick_sweep_mult
            elif osc_type == "OSC:SNARE":
                phase = (phase + (185.0 * pitch_mult) * dt_s) % 1.0
                tone = math.sin(two_pi * phase) * snare_tone_env
                noise = (rng.random() * 2.0 - 1.0) * snare_noise_env
                out[i] = (tone * 0.45 + noise * 0.55) * 0.9
                snare_tone_env *= snare_tone_mult
                snare_noise_env *= snare_noise_mult
            elif osc_type == "OSC:HAT":
                noise = (rng.random() * 2.0 - 1.0) * hat_env
                hp = noise - lp * 0.82
                lp = noise
                out[i] = max(-1.0, min(1.0, hp * 0.75))
                hat_env *= hat_env_mult
            elif osc_type == "OSC:CLAP":
                burst = 1.0 if (i < c1 or c2 < i < c3 or c4 < i < c5) else 0.35
                noise = (rng.random() * 2.0 - 1.0) * burst * clap_env
                out[i] = noise * 0.85
                clap_env *= clap_env_mult
            elif osc_type == "OSC:PULSE":
                phase = (phase + (C4_FREQ * pitch_mult) * dt_s) % 1.0
                out[i] = (0.82 if phase < pw else -0.82) * env
                env *= env_mult
            elif osc_type == "OSC:SAW":
                phase = (phase + (C4_FREQ * pitch_mult) * dt_s) % 1.0
                out[i] = (2.0 * phase - 1.0) * 0.80 * env
                env *= env_mult
            elif osc_type == "OSC:TRI":
                phase = (phase + (C4_FREQ * pitch_mult) * dt_s) % 1.0
                tri = 4.0 * abs(phase - 0.5) - 1.0
                out[i] = tri * 0.88 * env
                env *= env_mult
            else:  # OSC:SUB
                phase = (phase + (C4_FREQ * pitch_mult) * dt_s) % 1.0
                out[i] = math.sin(two_pi * phase) * 0.92 * env
                env *= env_mult

        # Micro fade-in/fade-out anti-click
        fi = min(32, n)
        for i in range(fi):
            out[i] *= i / float(fi)
        fo = min(96, n)
        for i in range(fo):
            out[n - 1 - i] *= i / float(fo)
        return out

    def _synthesize_custom_osc(self, inst_data, dur, n, dt_s, vib_freq, vib_depth, bnd_semis, rng):
        """Sintesi offline Mini-VST OSC:CUSTOM ottimizzata per RK3326."""
        p = getattr(inst_data, "osc_params", {})
        wave_name = p.get("wave", "SAW")
        pw = max(0.10, min(0.90, float(p.get("pw", 0.50))))
        sub_mix = max(0.0, min(1.0, float(p.get("sub_mix", 0.0))))
        fm_amt = max(0.0, min(1.0, float(p.get("fm_amt", 0.0))))
        fm_ratio = float(p.get("fm_ratio", 2.0))
        attack = max(0.0, min(0.150, float(p.get("attack", 0.002))))
        pitch_env_semi = max(-24, min(24, int(p.get("pitch_env", 0))))
        cutoff = max(0.05, min(1.0, float(p.get("cutoff", 1.0))))
        drive = max(0.0, min(1.0, float(p.get("drive", 0.0))))

        out = [0.0] * n
        inv_n = 1.0 / float(n)
        two_pi = 2.0 * math.pi
        two_pi_vib = two_pi * vib_freq * dt_s

        att_samples = max(32, int(attack * SAMPLE_RATE))
        inv_att = 1.0 / float(att_samples)
        dec_env = 1.0
        dec_mult = math.exp(-dt_s * (3.6 / dur))

        p_env = 1.0
        p_env_mult_32 = math.exp(-(32.0 * dt_s) * 26.0)
        has_mod = (vib_depth > 0.0) or (abs(bnd_semis) > 0.01) or (pitch_env_semi != 0)
        pitch_mult = 1.0

        phase = 0.0
        sub_phase = 0.0
        fm_phase = 0.0
        use_sub = sub_mix > 0.005
        use_fm = fm_amt > 0.005
        fm_scale = fm_amt * 0.55

        lp = 0.0
        use_lp = cutoff < 0.99
        alpha = cutoff * cutoff

        use_drive = drive > 0.01
        drv_gain = 1.0 + drive * 3.5

        hold_n = max(1, int((1.0 - pw) * 14.0) + 1)
        noise_val = 0.0
        inv_pw = 1.0 / pw
        inv_1mpw = 1.0 / (1.0 - pw)

        for i in range(n):
            if has_mod and (i & 31) == 0:
                semi_mod = bnd_semis * (i * inv_n) + pitch_env_semi * p_env
                if vib_depth > 0.0:
                    semi_mod += math.sin(two_pi_vib * i) * vib_depth
                pitch_mult = 2.0 ** (semi_mod / 12.0)
                p_env *= p_env_mult_32

            f_step = (C4_FREQ * pitch_mult) * dt_s
            phase = (phase + f_step) % 1.0
            if use_sub:
                sub_phase = (sub_phase + f_step * 0.5) % 1.0
            if use_fm:
                fm_phase = (fm_phase + f_step * fm_ratio) % 1.0
                p_eff = (phase + math.sin(two_pi * fm_phase) * fm_scale) % 1.0
            else:
                p_eff = phase

            if wave_name == "SINE":
                val = math.sin(two_pi * p_eff)
            elif wave_name == "TRI":
                if p_eff < pw:
                    val = -1.0 + 2.0 * (p_eff * inv_pw)
                else:
                    val = 1.0 - 2.0 * ((p_eff - pw) * inv_1mpw)
            elif wave_name == "SAW":
                val = 2.0 * p_eff - 1.0
            elif wave_name == "PULSE":
                val = 0.85 if p_eff < pw else -0.85
            elif wave_name == "NOISE":
                if (i % hold_n) == 0:
                    noise_val = rng.random() * 2.0 - 1.0
                val = noise_val
            else:  # CHIP (4-bit stepped wave + pw accent)
                stepped = int(p_eff * 16.0) / 7.5 - 1.0
                val = stepped * (1.0 if p_eff < pw else 0.72)

            if use_sub:
                sub_val = 0.85 if sub_phase < 0.5 else -0.85
                val = val * (1.0 - 0.40 * sub_mix) + sub_val * (0.65 * sub_mix)

            if use_lp:
                lp += alpha * (val - lp)
                val = lp

            if use_drive:
                x = val * drv_gain
                val = x / (1.0 + abs(x))

            amp = dec_env * (i * inv_att if i < att_samples else 1.0)
            dec_env *= dec_mult
            s_out = val * amp * 0.90
            if s_out > 1.0:
                s_out = 1.0
            elif s_out < -1.0:
                s_out = -1.0
            out[i] = s_out

        fo = min(96, n)
        for i in range(fo):
            out[n - 1 - i] *= i / float(fo)
        return out

    def get_sound(self, inst_data, semitone_offset=0, slice_pos=0):
        semi = max(-36, min(36, int(semitone_offset + inst_data.pitch_semi)))
        sl = max(0, min(15, int(slice_pos)))
        key = (semi, sl)
        if key in self.cache:
            return self.cache[key]

        snd = self._render_transposed(inst_data, semi, sl)
        if len(self.cache) >= 48:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = snd
        return snd

    def _render_transposed(self, inst_data, semi, slice_pos=0):
        return self._render_transposed_from(self.raw_samples, self.source_sr, inst_data, semi, slice_pos=slice_pos)

    def _resample_mono_floats(self, src, source_sr, semi, slice_pos=0):
        """Resample/slice di un buffer float mono senza creare oggetti Sound."""
        total_full = len(src)
        if total_full == 0:
            return []

        if slice_pos > 0 and total_full > 128:
            start_idx = min(total_full - 64, int((slice_pos / 16.0) * total_full))
            src = src[start_idx:]

        total_src = len(src)
        if semi == 0 and source_sr == SAMPLE_RATE and slice_pos == 0:
            return list(src)

        ratio = (2.0 ** (semi / 12.0)) * (source_sr / float(SAMPLE_RATE))
        ratio = max(0.125, min(8.0, ratio))
        out_len = max(64, min(SAMPLE_RATE * 2, int(total_src / ratio)))
        buf = [0.0] * out_len
        max_idx = total_src - 1

        for i in range(out_len):
            pos = i * ratio
            idx = int(pos)
            if idx >= max_idx:
                buf[i] = src[max_idx]
            else:
                frac = pos - idx
                buf[i] = src[idx] + (src[idx + 1] - src[idx]) * frac

        if slice_pos > 0:
            fi = min(32, out_len)
            for i in range(fi):
                buf[i] *= i / float(fi)

        fo = min(64, out_len)
        for i in range(fo):
            buf[out_len - 1 - i] *= i / float(fo)
        return buf

    def _render_transposed_from(self, src, source_sr, inst_data, semi, slice_pos=0):
        buf = self._resample_mono_floats(src, source_sr, semi, slice_pos=slice_pos)
        if not buf:
            return pygame.mixer.Sound(buffer=b"\x00\x00\x00\x00")
        return _mono_floats_to_stereo_sound(buf, gain=inst_data.volume)


class AudioEngine:
    """Motore audio SDL2 cache-based con clock interno a 6 tick per step."""

    def __init__(self, state, progress_cb=None):
        self.state = state
        self.mixer_ok = False
        try:
            init_info = pygame.mixer.get_init()
            if init_info is not None and init_info[0] != SAMPLE_RATE:
                pygame.mixer.quit()
                init_info = None
            if init_info is None:
                pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=2, buffer=256)
            pygame.mixer.set_num_channels(16)
            self.mixer_ok = True
        except pygame.error:
            self.mixer_ok = False

        # 2 canali alternati per traccia (0..7) + canale 8 dedicato all'audition
        self._track_chan_toggle = [0] * NUM_TRACKS
        self._last_audition_ts = 0.0
        self._track_fx_state = [
            {
                "active": False,
                "note": 60,
                "inst": 0,
                "vol": 13,
                "gain": 0.8,
                "channel_idx": t * 2,
                "delayed": False,
                "delay_tick": 0,
                "slice_pos": 0,
                "fx": {},
            }
            for t in range(NUM_TRACKS)
        ]

        # Pre-sintesi dei 8 strumenti base e pre-warm del groove demo
        self.cached_insts = []
        total_insts = len(self.state.instruments)
        for idx, inst in enumerate(self.state.instruments):
            self.cached_insts.append(CachedInstrument(inst))
            if progress_cb is not None:
                progress_cb(idx + 1, total_insts)
        self._prewarm_demo_notes()

        # Clock del sequencer disaccoppiato dal framerate UI (risoluzione ~1 ms)
        self._cur_tick = 0
        self._tick_accum = 0.0
        self._lock = threading.Lock()
        self._running = True
        self._seq_thread = threading.Thread(target=self._sequencer_loop, daemon=True)
        self._seq_thread.start()

    def shutdown(self):
        """Arresta il playback e chiude pulitamente il thread del sequencer."""
        self._running = False
        self.stop_playback()
        if self._seq_thread.is_alive():
            self._seq_thread.join(timeout=0.5)

    def _prewarm_demo_notes(self):
        """Pre-popola in cache le note attive nei pattern usati dalla Song (max 48)."""
        warmed = 0
        used_pids = set()
        for r in range(SONG_ROWS):
            for t in range(NUM_TRACKS):
                cid = self.state.song_grid[r][t]
                if cid < 0:
                    continue
                for crow in self.state.chains[cid]:
                    if crow.phrase < 0 or (crow.phrase, crow.transpose) in used_pids:
                        continue
                    used_pids.add((crow.phrase, crow.transpose))
                    for step in self.state.phrases[crow.phrase]:
                        if step.active:
                            inst_idx = max(0, min(len(self.cached_insts) - 1, step.inst))
                            inst_data = self.state.instruments[inst_idx]
                            eff_note = max(0, min(127, step.note + crow.transpose))
                            self.cached_insts[inst_idx].get_sound(
                                inst_data, eff_note - inst_data.root_note, slice_pos=step.slice_pos
                            )
                            warmed += 1
                            if warmed >= 48:
                                return

        if warmed == 0:
            for phrase in self.state.phrases[:8]:
                for step in phrase:
                    if step.active:
                        inst_idx = max(0, min(len(self.cached_insts) - 1, step.inst))
                        inst_data = self.state.instruments[inst_idx]
                        self.cached_insts[inst_idx].get_sound(
                            inst_data, step.note - inst_data.root_note, slice_pos=step.slice_pos
                        )

    def start_playback(self, mode="SONG"):
        s = self.state
        with self._lock:
            s.play_mode = mode
            s.playing = True
            self._cur_tick = 0
            self._tick_accum = 0.0

            for t in range(NUM_TRACKS):
                self._track_fx_state[t]["active"] = False
                self._track_fx_state[t]["delayed"] = False
                self._track_fx_state[t]["fx"] = {}
                if mode == "ROW":
                    s.play_song_row[t] = s.song_row
                    s.play_loop_start[t] = s.song_row
                    s.play_loop_end[t] = s.song_row
                else:
                    start_r = s.song_row
                    top, bot = s.get_song_contiguous_bounds(t, start_r)
                    s.play_song_row[t] = start_r
                    s.play_loop_start[t] = top
                    s.play_loop_end[t] = bot

                s.play_chain_row[t] = 0
                s.play_step[t] = 0

            # Trigger immediato dello step iniziale al tasto START
            self._trigger_step_all_tracks()
            for t in range(NUM_TRACKS):
                self._process_subtick_fx(t, 0)

    def stop_playback(self):
        with self._lock:
            self.state.playing = False
            self._cur_tick = 0
            self._tick_accum = 0.0
        if self.mixer_ok:
            for ch_idx in range(NUM_TRACKS * 2):
                pygame.mixer.Channel(ch_idx).fadeout(25)

    def rebuild_instrument_safe(self, inst_idx):
        """Sintetizza fuori dal lock e scambia atomicamente buffer e cache per zero jitter live."""
        idx = max(0, min(len(self.cached_insts) - 1, inst_idx))
        inst_data = self.state.instruments[idx]
        cached = self.cached_insts[idx]
        new_raw, new_sr, root_semi, root_snd = cached.prepare_source(inst_data)
        with self._lock:
            cached.raw_samples = new_raw
            cached.source_sr = new_sr
            cached.cache = {(root_semi, 0): root_snd}
            inst_data.reload_source = False
            inst_data.dirty = False

    def apply_buffer_to_instrument(self, inst_idx, new_samples, new_sr=None):
        """Aggiorna atomicamente un buffer elaborato offline (Auto-Trim / Normalize)."""
        idx = max(0, min(len(self.cached_insts) - 1, inst_idx))
        inst_data = self.state.instruments[idx]
        cached = self.cached_insts[idx]
        sr = cached.source_sr if new_sr is None else new_sr
        root_semi = max(-36, min(36, int(inst_data.pitch_semi)))
        root_snd = cached._render_transposed_from(new_samples, sr, inst_data, root_semi, slice_pos=0)
        with self._lock:
            cached.raw_samples = list(new_samples)
            cached.source_sr = sr
            cached.cache = {(root_semi, 0): root_snd}
            inst_data.reload_source = False
            inst_data.dirty = False

    def audition(self, inst_idx, midi_note=60, vol=13):
        """Preascolto istantaneo con debounce (~65 ms) anti-scatti."""
        if not self.mixer_ok:
            return
        now = time.monotonic()
        if now - self._last_audition_ts < 0.065:
            return
        self._last_audition_ts = now

        idx = max(0, min(len(self.cached_insts) - 1, inst_idx))
        with self._lock:
            inst_data = self.state.instruments[idx]
            self.cached_insts[idx].ensure_fresh(inst_data)
            snd = self.cached_insts[idx].get_sound(inst_data, midi_note - inst_data.root_note)
        gain = max(0.0, min(1.0, (vol / 15.0) * self.state.master_vol))
        ch = pygame.mixer.Channel(8)
        ch.set_volume(gain)
        ch.play(snd)
        self.state.master_vu = max(self.state.master_vu, gain * 0.8)

    def poll_midi_queue(self, hw):
        """Suona eventuali Note-On arrivate dalla tastiera USB-MIDI."""
        if hw is None:
            return
        while hw.midi_note_queue:
            note, vel = hw.midi_note_queue.popleft()
            vol_step = max(1, min(15, int((vel / 127.0) * 15)))
            self.audition(self.state.active_inst, midi_note=note, vol=vol_step)

    def _get_tick_duration(self, step_idx):
        s = self.state
        base_step = 60.0 / max(40, s.bpm) / 4.0
        swing_amt = (s.swing - 50) * 0.015
        factor = (1.0 + swing_amt) if (step_idx % 2 == 0) else (1.0 - swing_amt)
        return max(0.004, (base_step * factor) / TICKS_PER_STEP)

    def _sequencer_loop(self):
        """Thread daemon ad alta precisione (~1 ms) per il clock musicale a 6 tick/step."""
        last_t = time.perf_counter()
        while self._running:
            now = time.perf_counter()
            dt = now - last_t
            last_t = now
            if dt > 0.1:
                dt = 0.001

            with self._lock:
                s = self.state
                if s.playing:
                    self._tick_accum += dt
                    safety = 0
                    while self._tick_accum >= self._get_tick_duration(s.play_step[0]) and safety < 12:
                        tick_dur = self._get_tick_duration(s.play_step[0])
                        self._tick_accum -= tick_dur
                        self._cur_tick = (self._cur_tick + 1) % TICKS_PER_STEP
                        if self._cur_tick == 0:
                            self._advance_step_all_tracks()
                            self._trigger_step_all_tracks()
                        for t in range(NUM_TRACKS):
                            self._process_subtick_fx(t, self._cur_tick)
                        safety += 1
                else:
                    self._tick_accum = 0.0

            time.sleep(0.001)

    def update(self, dt, hw=None):
        """Solo decadimento grafico dei VU-meter, MIDI activity, toast e polling MIDI a 30 FPS."""
        s = self.state
        if s.toast_timer > 0.0:
            s.toast_timer = max(0.0, s.toast_timer - dt)
            if s.toast_timer == 0.0:
                s.toast_msg = ""

        # Decadimento morbido dei VU-meter e MIDI activity
        decay = max(0.0, 1.0 - dt * 9.5)
        for t in range(NUM_TRACKS):
            s.live_vu[t] *= decay
        s.master_vu *= decay
        s.midi_activity = max(0.0, s.midi_activity - dt * 4.0)

        self.poll_midi_queue(hw)

    def _trigger_step_all_tracks(self):
        for t in range(NUM_TRACKS):
            self._trigger_track_step(t)

    def _play_track_sound(self, t, target_note, inst_idx, gain, replace_channel=False, slice_pos=0):
        """Riproduce un campione già pre-renderizzato dalla cache su un canale della traccia."""
        if not self.mixer_ok:
            return
        s = self.state
        inst_data = s.instruments[inst_idx]
        self.cached_insts[inst_idx].ensure_fresh(inst_data)
        snd = self.cached_insts[inst_idx].get_sound(
            inst_data, target_note - inst_data.root_note, slice_pos=slice_pos
        )

        st_fx = self._track_fx_state[t]
        if replace_channel:
            ch_idx = st_fx["channel_idx"]
        else:
            ch_offset = self._track_chan_toggle[t]
            self._track_chan_toggle[t] ^= 1
            ch_idx = t * 2 + ch_offset
            st_fx["channel_idx"] = ch_idx

        ch = pygame.mixer.Channel(ch_idx)
        ch.set_volume(gain)
        ch.play(snd)

        s.live_vu[t] = max(s.live_vu[t], gain)
        s.master_vu = max(s.master_vu, gain * 0.92)

    def _is_track_audible(self, t):
        s = self.state
        any_solo = any(s.track_solo)
        return s.track_solo[t] if any_solo else not s.track_muted[t]

    def _process_subtick_fx(self, track_idx, tick_idx):
        """Gestisce ARP, CUT, RET, DLY e PIT sui 6 tick/step usando solo buffer in cache."""
        st_fx = self._track_fx_state[track_idx]
        if not st_fx["active"] or not self.mixer_ok:
            return
        if not self._is_track_audible(track_idx):
            return

        fx = st_fx["fx"]
        if not fx:
            return

        if st_fx["delayed"]:
            if tick_idx < st_fx["delay_tick"]:
                return
            st_fx["delayed"] = False
            self._play_track_sound(
                track_idx, st_fx["note"], st_fx["inst"], st_fx["gain"],
                replace_channel=False, slice_pos=st_fx["slice_pos"],
            )
            return

        if "CUT" in fx:
            cut_tick = max(1, min(5, fx["CUT"] & 0x0F))
            if tick_idx == cut_tick:
                pygame.mixer.Channel(st_fx["channel_idx"]).fadeout(12)
                st_fx["active"] = False
                return

        if tick_idx == 0:
            return

        retrigger = False
        semi_offset = 0

        if "RET" in fx:
            ret_div = max(1, min(3, fx["RET"] & 0x0F))
            if (tick_idx % ret_div) == 0:
                retrigger = True

        if "ARP" in fx:
            arp_val = fx["ARP"]
            x = (arp_val >> 4) & 0x0F
            y = arp_val & 0x0F
            if x != 0 or y != 0:
                semi_offset += (0, x, y)[tick_idx % 3]
                retrigger = True

        if "PIT" in fx:
            pval = fx["PIT"]
            sval = (pval - 256) if pval >= 128 else pval
            pit_step = max(-6, min(6, sval))
            if pit_step != 0:
                semi_offset += max(-24, min(24, pit_step * tick_idx))
                retrigger = True

        if retrigger:
            target_note = max(0, min(127, st_fx["note"] + semi_offset))
            replace_ch = ("ARP" in fx and (fx["ARP"] & 0xFF) != 0) or ("PIT" in fx)
            self._play_track_sound(
                track_idx, target_note, st_fx["inst"], st_fx["gain"],
                replace_channel=replace_ch, slice_pos=st_fx["slice_pos"],
            )

    def _trigger_track_step(self, t):
        s = self.state
        st_fx = self._track_fx_state[t]
        sr = s.play_song_row[t]
        cid = s.song_grid[sr][t]
        if cid < 0:
            s.live_labels[t] = "---"
            s.waterfall_history[t].appendleft(None)
            st_fx["active"] = False
            return

        crow = s.chains[cid][s.play_chain_row[t]]
        pid = crow.phrase
        if pid < 0:
            s.live_labels[t] = f"C{cid:02X}>--"
            s.waterfall_history[t].appendleft(None)
            st_fx["active"] = False
            return

        s.live_labels[t] = f"C{cid:02X}>P{pid:02X}"
        step = s.phrases[pid][s.play_step[t]]
        if not step.active:
            s.waterfall_history[t].appendleft(None)
            if step.fx_cmd == "CUT" and self.mixer_ok:
                pygame.mixer.Channel(st_fx["channel_idx"]).fadeout(12)
            st_fx["active"] = False
            return

        eff_note = max(0, min(127, step.note + crow.transpose))
        s.waterfall_history[t].appendleft((eff_note, step.inst, midi_to_str(eff_note)))

        inst_idx = max(0, min(len(self.cached_insts) - 1, step.inst))
        inst_data = s.instruments[inst_idx]

        # Combina tasselli attivi dello strumento + eventuale FX dello step Phrase
        fx = {}
        for slot in inst_data.fx_slots:
            if slot["enabled"] and slot["cmd"] in ("ARP", "CUT", "RET", "DLY", "PIT"):
                fx[slot["cmd"]] = slot["val"] & 0xFF
        if step.fx_cmd and step.fx_cmd != "---" and step.fx_cmd in ("ARP", "CUT", "RET", "DLY", "PIT"):
            fx[step.fx_cmd] = step.fx_val & 0xFF

        # Limiter leggero live sul guadagno combinato
        gain = (step.vol / 15.0) * s.track_vol[t] * s.master_vol
        gain = max(0.0, min(0.98, gain))

        dly_tick = min(5, fx["DLY"] & 0x0F) if ("DLY" in fx and (fx["DLY"] & 0x0F) > 0) else 0
        st_fx["active"] = True
        st_fx["note"] = eff_note
        st_fx["inst"] = inst_idx
        st_fx["vol"] = step.vol
        st_fx["gain"] = gain
        st_fx["delayed"] = dly_tick > 0
        st_fx["delay_tick"] = dly_tick
        st_fx["slice_pos"] = step.slice_pos
        st_fx["fx"] = fx

        if not self._is_track_audible(t) or not self.mixer_ok:
            return

        if not st_fx["delayed"]:
            self._play_track_sound(
                t, eff_note, inst_idx, gain, replace_channel=False, slice_pos=step.slice_pos
            )

    def _advance_step_all_tracks(self):
        s = self.state
        for t in range(NUM_TRACKS):
            s.play_step[t] += 1
            if s.play_step[t] < PHRASE_STEPS:
                continue
            s.play_step[t] = 0

            sr = s.play_song_row[t]
            cid = s.song_grid[sr][t]
            if cid >= 0:
                next_cr = s.play_chain_row[t] + 1
                # Avanza nella Chain finché ci sono righe non vuote (o fino a 16)
                if next_cr < CHAIN_ROWS and s.chains[cid][next_cr].phrase >= 0:
                    s.play_chain_row[t] = next_cr
                    continue
                s.play_chain_row[t] = 0

            # In modalità SONG avanza dentro il blocco contiguo della Song
            if s.play_mode == "SONG":
                next_sr = sr + 1
                top, bot = s.get_song_contiguous_bounds(t, sr)
                s.play_loop_start[t] = top
                s.play_loop_end[t] = bot
                if next_sr <= bot:
                    s.play_song_row[t] = next_sr
                else:
                    s.play_song_row[t] = top

    # ------------------------------------------------------------------
    # Renderer Offline Song WAV + Mastering DSP (Step 5)
    # ------------------------------------------------------------------

    @staticmethod
    def _build_step_fx_dict(inst_data, step):
        fx = {}
        for slot in inst_data.fx_slots:
            if slot["enabled"] and slot["cmd"] in ("ARP", "CUT", "RET", "DLY", "PIT"):
                fx[slot["cmd"]] = slot["val"] & 0xFF
        if step.fx_cmd and step.fx_cmd != "---" and step.fx_cmd in ("ARP", "CUT", "RET", "DLY", "PIT"):
            fx[step.fx_cmd] = step.fx_val & 0xFF
        return fx

    @staticmethod
    def _apply_offline_mastering(buf, master_fx):
        """Applica in cascata offline: Saturatore, Reverb leggero e Compressore/Limiter."""
        n = len(buf)
        if n == 0:
            return buf

        sat_drive = max(0.0, min(1.0, float(master_fx.get("sat_drive", 0.20))))
        reverb_mix = max(0.0, min(1.0, float(master_fx.get("reverb_mix", 0.15))))
        comp_amt = max(0.0, min(1.0, float(master_fx.get("comp_amt", 0.35))))

        # 1. Saturatore morbido (soft-clip dry/wet)
        if sat_drive > 0.01:
            drv = 1.0 + sat_drive * 3.0
            dry = 1.0 - 0.45 * sat_drive
            wet = sat_drive
            for i in range(n):
                x = buf[i]
                xd = x * drv
                sat = xd / (1.0 + (-xd if xd < 0.0 else xd))
                buf[i] = x * dry + sat * wet

        # 2. Reverb leggero pure-Python (4 comb paralleli con damping LP)
        if reverb_mix > 0.01:
            delays = (673, 887, 1103, 1319)
            lines = [[0.0] * d for d in delays]
            ptrs = [0, 0, 0, 0]
            lps = [0.0, 0.0, 0.0, 0.0]
            fb = 0.56
            damp = 0.65
            dry_g = 1.0 - 0.35 * reverb_mix
            wet_g = 0.42 * reverb_mix
            for i in range(n):
                x = buf[i]
                acc = 0.0
                for c in range(4):
                    dl = lines[c]
                    p = ptrs[c]
                    d_out = dl[p]
                    lps[c] += damp * (d_out - lps[c])
                    dl[p] = x + lps[c] * fb
                    ptrs[c] = (p + 1) if (p + 1 < delays[c]) else 0
                    acc += d_out
                buf[i] = x * dry_g + (acc * 0.25) * wet_g

        # 3. Compressore (envelope follower) + Brickwall Limiter a 0.98
        if comp_amt > 0.01:
            thresh = 0.72 - comp_amt * 0.42
            ratio_inv = 1.0 / (1.0 + comp_amt * 3.5)
            makeup = 1.0 + comp_amt * 0.52
            env = 0.0
            att_c = 0.08
            rel_c = 0.0025
            for i in range(n):
                x = buf[i]
                ax = -x if x < 0.0 else x
                env += (att_c if ax > env else rel_c) * (ax - env)
                if env > thresh and env > 1e-6:
                    target_env = thresh + (env - thresh) * ratio_inv
                    g = (target_env / env) * makeup
                else:
                    g = makeup
                y = x * g
                if y > 0.98:
                    y = 0.98
                elif y < -0.98:
                    y = -0.98
                buf[i] = y
        else:
            for i in range(n):
                y = buf[i]
                if y > 0.98:
                    buf[i] = 0.98
                elif y < -0.98:
                    buf[i] = -0.98

        return buf

    def export_song_wav(self, filepath, loops=2):
        """Renderizza offline la Song (00..ultima riga attiva * loops) con mastering DSP."""
        self.stop_playback()
        s = self.state

        last_row = -1
        for r in range(SONG_ROWS):
            if any(s.song_grid[r][t] >= 0 for t in range(NUM_TRACKS)):
                last_row = r
        if last_row < 0:
            return False

        loops = max(1, min(8, int(loops)))
        max_samples = SAMPLE_RATE * 90  # cap di sicurezza 90s per RAM R36S

        for idx in range(len(self.cached_insts)):
            self.rebuild_instrument_safe(idx)

        with self._lock:
            inst_snaps = [
                (list(c.raw_samples), c.source_sr, s.instruments[i])
                for i, c in enumerate(self.cached_insts)
            ]

        active_tracks = [
            t for t in range(NUM_TRACKS)
            if any(s.song_grid[r][t] >= 0 for r in range(last_row + 1))
        ]
        if not active_tracks:
            return False

        tr_sr = [0] * NUM_TRACKS
        tr_cr = [0] * NUM_TRACKS
        tr_st = [0] * NUM_TRACKS
        tr_loops = [0] * NUM_TRACKS

        fx_sim = [
            {"active": False, "note": 60, "inst": 0, "gain": 0.0, "slice": 0,
             "delayed": False, "delay_tick": 0, "fx": {}, "open_idx": -1}
            for _ in range(NUM_TRACKS)
        ]

        events = []  # [start_smp, end_smp_or_None, inst_idx, semi, slice_pos, gain]
        sample_f = 0.0
        tick_idx = 0

        while int(sample_f) < max_samples:
            cur_smp = int(sample_f)

            for t in range(NUM_TRACKS):
                st_f = fx_sim[t]
                if tick_idx == 0:
                    sr = tr_sr[t]
                    cid = s.song_grid[sr][t]
                    if cid < 0 or not self._is_track_audible(t):
                        st_f["active"] = False
                    else:
                        crow = s.chains[cid][tr_cr[t]]
                        pid = crow.phrase
                        if pid < 0:
                            st_f["active"] = False
                        else:
                            step = s.phrases[pid][tr_st[t]]
                            if not step.active:
                                if step.fx_cmd == "CUT" and st_f["open_idx"] >= 0:
                                    events[st_f["open_idx"]][1] = cur_smp
                                    st_f["open_idx"] = -1
                                st_f["active"] = False
                            else:
                                inst_idx = max(0, min(len(inst_snaps) - 1, step.inst))
                                inst_data = s.instruments[inst_idx]
                                eff_note = max(0, min(127, step.note + crow.transpose))
                                gain = (step.vol / 15.0) * s.track_vol[t] * s.master_vol * inst_data.volume
                                gain = max(0.0, min(0.98, gain))
                                fx = self._build_step_fx_dict(inst_data, step)
                                dly_t = min(5, fx["DLY"] & 0x0F) if ("DLY" in fx and (fx["DLY"] & 0x0F) > 0) else 0
                                st_f["active"] = True
                                st_f["note"] = eff_note
                                st_f["inst"] = inst_idx
                                st_f["gain"] = gain
                                st_f["slice"] = step.slice_pos
                                st_f["delayed"] = dly_t > 0
                                st_f["delay_tick"] = dly_t
                                st_f["fx"] = fx
                                if not st_f["delayed"]:
                                    ev_i = len(events)
                                    events.append([cur_smp, None, inst_idx, eff_note - inst_data.root_note, step.slice_pos, gain])
                                    st_f["open_idx"] = ev_i
                elif st_f["active"]:
                    fx = st_f["fx"]
                    if st_f["delayed"]:
                        if tick_idx >= st_f["delay_tick"]:
                            st_f["delayed"] = False
                            inst_data = s.instruments[st_f["inst"]]
                            ev_i = len(events)
                            events.append([cur_smp, None, st_f["inst"], st_f["note"] - inst_data.root_note, st_f["slice"], st_f["gain"]])
                            st_f["open_idx"] = ev_i
                    elif "CUT" in fx and tick_idx == max(1, min(5, fx["CUT"] & 0x0F)):
                        if st_f["open_idx"] >= 0:
                            events[st_f["open_idx"]][1] = cur_smp
                            st_f["open_idx"] = -1
                        st_f["active"] = False
                    elif fx:
                        retrig = False
                        semi_off = 0
                        if "RET" in fx and (tick_idx % max(1, min(3, fx["RET"] & 0x0F))) == 0:
                            retrig = True
                        if "ARP" in fx:
                            av = fx["ARP"]
                            ax, ay = (av >> 4) & 0x0F, av & 0x0F
                            if ax != 0 or ay != 0:
                                semi_off += (0, ax, ay)[tick_idx % 3]
                                retrig = True
                        if "PIT" in fx:
                            pv = fx["PIT"]
                            sv = (pv - 256) if pv >= 128 else pv
                            p_step = max(-6, min(6, sv))
                            if p_step != 0:
                                semi_off += max(-24, min(24, p_step * tick_idx))
                                retrig = True
                        if retrig:
                            if (("ARP" in fx and (fx["ARP"] & 0xFF) != 0) or ("PIT" in fx)) and st_f["open_idx"] >= 0:
                                events[st_f["open_idx"]][1] = cur_smp
                            inst_data = s.instruments[st_f["inst"]]
                            tgt = max(0, min(127, st_f["note"] + semi_off))
                            ev_i = len(events)
                            events.append([cur_smp, None, st_f["inst"], tgt - inst_data.root_note, st_f["slice"], st_f["gain"]])
                            st_f["open_idx"] = ev_i

            tick_dur = self._get_tick_duration(tr_st[active_tracks[0]])
            sample_f += tick_dur * SAMPLE_RATE
            tick_idx = (tick_idx + 1) % TICKS_PER_STEP

            if tick_idx == 0:
                for t in range(NUM_TRACKS):
                    tr_st[t] += 1
                    if tr_st[t] < PHRASE_STEPS:
                        continue
                    tr_st[t] = 0
                    sr = tr_sr[t]
                    cid = s.song_grid[sr][t]
                    if cid >= 0:
                        nc = tr_cr[t] + 1
                        if nc < CHAIN_ROWS and s.chains[cid][nc].phrase >= 0:
                            tr_cr[t] = nc
                            continue
                        tr_cr[t] = 0
                    tr_sr[t] += 1
                    if tr_sr[t] > last_row:
                        tr_sr[t] = 0
                        tr_loops[t] += 1

                if all(tr_loops[t] >= loops for t in active_tracks):
                    break

        song_len = min(max_samples, int(sample_f) + int(SAMPLE_RATE * 0.8))
        if song_len <= 0:
            return False

        mix_buf = [0.0] * song_len
        note_cache = {}
        for start_smp, end_smp, inst_idx, semi_off, sl_pos, gain in events:
            if start_smp >= song_len:
                continue
            inst_raw, inst_sr, inst_data = inst_snaps[inst_idx]
            semi = max(-36, min(36, int(semi_off + inst_data.pitch_semi)))
            key = (inst_idx, semi, sl_pos)
            nbuf = note_cache.get(key)
            if nbuf is None:
                nbuf = self.cached_insts[inst_idx]._resample_mono_floats(
                    inst_raw, inst_sr, semi, slice_pos=sl_pos
                )
                note_cache[key] = nbuf

            limit = song_len if end_smp is None else min(song_len, end_smp)
            copy_n = min(len(nbuf), limit - start_smp)
            if copy_n <= 0:
                continue
            if end_smp is not None and copy_n < len(nbuf):
                fade_n = min(48, copy_n)
                solid_n = copy_n - fade_n
                for k in range(solid_n):
                    mix_buf[start_smp + k] += nbuf[k] * gain
                for k in range(fade_n):
                    env_f = (fade_n - k) / float(fade_n)
                    mix_buf[start_smp + solid_n + k] += nbuf[solid_n + k] * gain * env_f
            else:
                for k in range(copy_n):
                    mix_buf[start_smp + k] += nbuf[k] * gain

        self._apply_offline_mastering(mix_buf, s.master_fx)
        return save_wav_mono_16bit(filepath, mix_buf, SAMPLE_RATE)

    @staticmethod
    def _encode_vlq(val):
        buf = [val & 0x7F]
        val >>= 7
        while val > 0:
            buf.append((val & 0x7F) | 0x80)
            val >>= 7
        buf.reverse()
        return bytes(buf)

    def export_song_midi(self, filepath, loops=2):
        """Esporta la Song come Standard MIDI File Format 1 (Tempo + T1..T4) in pure Python."""
        s = self.state
        last_row = -1
        for r in range(SONG_ROWS):
            if any(s.song_grid[r][t] >= 0 for t in range(NUM_TRACKS)):
                last_row = r
        if last_row < 0:
            return False

        loops = max(1, min(8, int(loops)))
        ppqn = 480
        ticks_16th = 120

        # Track 0: Tempo + Time Signature
        t0_data = io.BytesIO()
        us_per_qn = int(round(60000000.0 / max(40, s.bpm)))
        t0_data.write(b"\x00\xFF\x51\x03" + struct.pack(">I", us_per_qn)[1:])
        t0_data.write(b"\x00\xFF\x58\x04\x04\x02\x18\x08")
        t0_data.write(b"\x00\xFF\x2F\x00")
        tracks_bytes = [t0_data.getvalue()]

        # Tracks 1..4: T1..T4
        for t in range(NUM_TRACKS):
            ev_list = []  # (abs_tick, order_priority, bytes_msg)
            tick = 0
            audible = self._is_track_audible(t)

            for _ in range(loops):
                for sr in range(last_row + 1):
                    cid = s.song_grid[sr][t]
                    if cid < 0:
                        tick += PHRASE_STEPS * ticks_16th
                        continue

                    chain_rows = [crow for crow in s.chains[cid] if crow.phrase >= 0]
                    if not chain_rows:
                        tick += PHRASE_STEPS * ticks_16th
                        continue

                    for crow in chain_rows:
                        pid = crow.phrase
                        for st_idx in range(PHRASE_STEPS):
                            step = s.phrases[pid][st_idx]
                            if audible and step.active:
                                eff_note = max(0, min(127, step.note + crow.transpose))
                                vel = max(1, min(127, int(round((step.vol / 15.0) * 127))))
                                dur_ticks = 100
                                if step.fx_cmd == "CUT":
                                    ct = max(1, min(5, step.fx_val & 0x0F))
                                    dur_ticks = max(20, int((ticks_16th * ct) / TICKS_PER_STEP))
                                ev_list.append((tick, 1, bytes((0x90 | t, eff_note, vel))))
                                ev_list.append((tick + dur_ticks, 0, bytes((0x80 | t, eff_note, 0))))
                            tick += ticks_16th

            ev_list.sort(key=lambda item: (item[0], item[1]))
            tb = io.BytesIO()
            tname = f"GGrain T{t + 1}".encode("ascii")
            tb.write(b"\x00\xFF\x03" + self._encode_vlq(len(tname)) + tname)
            prev_t = 0
            for abs_t, _, msg in ev_list:
                dt = max(0, abs_t - prev_t)
                prev_t = abs_t
                tb.write(self._encode_vlq(dt) + msg)
            tb.write(b"\x00\xFF\x2F\x00")
            tracks_bytes.append(tb.getvalue())

        try:
            parent = os.path.dirname(filepath)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(filepath, "wb") as f:
                f.write(b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks_bytes), ppqn))
                for tb in tracks_bytes:
                    f.write(b"MTrk" + struct.pack(">I", len(tb)) + tb)
            return True
        except Exception:
            return False
