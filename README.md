```text
 ██████╗  ██████╗ ██████╗  █████╗ ██╗███╗   ██╗
██╔════╝ ██╔════╝ ██╔══██╗██╔══██╗██║████╗  ██║
██║  ███╗██║  ███╗██████╔╝███████║██║██╔██╗ ██║
██║   ██║██║   ██║██╔══██╗██╔══██║██║██║╚██╗██║
╚██████╔╝╚██████╔╝██║  ██║██║  ██║██║██║ ╚████║
 ╚═════╝  ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═╝╚═╝╚═╝  ╚═══╝
  >> 4-TRACK GRANULAR WORKSTATION & CHIP-TRACKER <<
  >> CODED IN PURE PYTHON BY:  [ GAS1312 ]  <<
  >>     (with the precious help of gemini)     <<

# GGrain v2.0

A minimalist, LSDJ-inspired music tracker and groovebox built in pure Python + Pygame, engineered specifically for the **R36S handheld console (RK3326 / KNULLI OS)**.

Zero NumPy dependency, fixed 30 FPS UI, 22050 Hz low-latency pre-baked audio engine, and full gamepad-driven workflow.

## Features
- **LSDJ-style Workflow:** Song Matrix (`CENTER`), Split-screen Chain/Phrase Tracker (`DX`), double-tap `A` for new Chains/Phrases, `L2`/`R2` Song row navigation, and automatic session resume (`autosave.json`).
- **Instrument Studio & FX (`DX-DX`):** 8 shared slots (`I01`–`I08`), pre-baked `VIB`/`BND` and 6-tick sub-step FX (`ARP`, `CUT`, `RET`, `DLY`, `PIT`).
- **Mini-VST Oscillator (`SX-SX`):** Custom offline-rendered synth (`SINE`, `TRI`, `SAW`, `PULSE`, `NOISE`, `CHIP`) with FM, Sub, Pitch Envelope, 1-pole LP Filter, Drive, and WAV export.
- **Sampler & USB Mic (`SX`):** Recursive WAV browser, Start/End trim, Auto-Trim, Normalize, and USB Mic recording.
- **Live Mixer, Mastering & MIDI (`DOWN`):** 4-track mixer + offline WAV export (Saturator, Reverb, Compressor/Limiter), Standard MIDI Format 1 Export, and single-track MIDI Import.
- **Minimal Dark UI & 4-Color Themes (`UP`):** Fully customizable 4-color themes with auto-derived 4-shade track palettes, particle splash screen, and built-in Shortcuts Guide (`SELECT + Y`).

## Installation on R36S (KNULLI OS)
1. Download `GGrain_v2.0_KNULLI.zip` from the [Releases](../../releases) page.
2. Extract its contents into `/userdata/roms/ports/` on your microSD card.
3. Refresh your game list in KNULLI OS and launch **GGrain** from the **Ports** section.

## Quick Controls (R36S)
- `SELECT + D-Pad`: Navigate the 7 rooms
- `SELECT + Y`: Open the built-in Shortcuts Guide
- `START`: Play / Stop (`R1 + START` forces Song mode)
- `L3` or `SELECT + B`: Mute / Unmute active track
- `R3`: Audition active instrument
- `SELECT + START` (or `SELECT + FN`): Autosave and safe exit to KNULLI OS

## License

Released under the **MIT License** — Created by **Gas1312** *(with the precious help of Gemini)*.

## Tutorial

See [TUTORIAL.md](TUTORIAL.md) for a step-by-step song walkthrough.