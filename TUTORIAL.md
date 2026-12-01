# GGrain v2.0 // Quickstart Tutorial: Building Your First 4-Bar Song

In **GGrain v2.0**, everything is organized around a **7-room cross map** controlled with **`SELECT + D-Pad`** (PC: `RShift` or `Backspace` + Arrows):

- **`CENTER` (SONG):** 4-track LSDJ-style Song Matrix (`T1`–`T4`, rows `00`–`1F`).
- **`DX` (Right — TRK):** Split-screen **Chain** (left) + **Phrase** (right, 16 steps).
- **`DX-DX` (Right ×2 — INS):** Instrument Studio (`I01`–`I08`) & 4 LSDJ FX Tiles.
- **`SX` (Left — SMP):** WAV Sample Browser, Trim Start/End, Auto-Trim, Normalize & USB Mic Recorder.
- **`SX-SX` (Left ×2 — OSC):** Mini-VST Oscillator (Wave, PW, Sub, FM, Pitch Env, LP Filter, Drive).
- **`UP` (SYS):** BPM, Swing, 8 Project Slots, Rename, 4-Color Theme Editor, Reset & Exit.
- **`DOWN` (MST):** Live 4-Track Mixer, Offline Mastering (WAV Export) & MIDI Export/Import.

> **Tip:** Press **`SELECT + Y`** (`RShift + S` on PC) at any time to open the built-in **Shortcuts Guide**.

Follow this button-by-button walkthrough to build a complete **4-bar electronic groove** (Kick + Minor Bassline + Off-beat Hi-Hat + Arpeggio) directly on your R36S *(PC keyboard equivalents are shown in brackets)*.

---

## Step 1: Start a Clean Project (`UP`)

On the very first boot, GGrain loads a demo groove so you can test audio immediately. Let's clear it to build your own track from scratch:

1. Press **`SELECT + Up`** (`RShift + Up`) to open **`UP` (SYSTEM MENU)**.
2. Press **`D-Pad Down`** to highlight **`RESET PROJECT`**.
3. Press **`A`** (`Z`) twice to confirm and clear the project.
4. *(Optional)* Highlight **`TEMPO (BPM)`** and use **`Left / Right`** to set your tempo (e.g., `124 BPM`).
5. Press **`SELECT + Down`** to return to **`CENTER` (SONG)**.

---

## Step 2: Create a 4/4 Kick & Fill on `T1` (`CENTER` -> `DX`)

GGrain comes with 8 ready-to-use default instruments (`I01 KICK`, `I02 SNARE`, `I03 HAT`, `I04 CLAP`, `I05 PULSE`, `I06 SAW`, `I07 TRI`, `I08 SUB`).

1. In **`CENTER`**, make sure your cursor is on **`T1`**, row **`00`**.
2. **Double-tap `A`** (`Z` twice quickly): this creates a brand-new Chain **`C00`** already linked to Phrase **`P00`**.
3. Press **`SELECT + Right`** to jump straight into **`DX` (PHRASE `P00`)**.
4. **Program a 4/4 Kick (`I01 KICK`):**
   - On step **`00`**, tap **`A`** (`Z`) to place a note (`C-4`, `I01 KICK`).
   - Move down to step **`04`** -> tap **`A`**.
   - Move down to step **`08`** -> tap **`A`**.
   - Move down to step **`0C`** -> tap **`A`**.
5. **Create a fill variation for Bar 4 without leaving `DX`:**
   - Press **`R2`** (`2` on PC) to move down to Song row **`01`** -> press **`A`** to assign **`C00`**.
   - Press **`R2`** to row **`02`** -> press **`A`** to assign **`C00`**.
   - Press **`R2`** to row **`03`** -> press **`X`** (`A` on PC) to **clone** `C00` into a new Chain, or double-tap **`A`** for a new Chain.
   - Enter its Phrase (`Y` or `Right`), go to step **`0E`** (step 14) and tap **`A`** to add a turnaround kick.

---

## Step 3: Program a Minor Bassline on `T2` (`DX`)

1. Press **`R1`** (`W`) to switch to **`T2`**, and press **`L2`** (`1`) until the header shows **`R00`** (Song row `00`).
2. **Double-tap `A`** (`Z` twice) to create a new Chain & Phrase on `T2`.
3. Press **`Y`** (`S`) to focus the **PHRASE** pane:
   - On step **`00`**, hold **`A + Right`** (`Z + Right`) until the instrument column shows **`I08 SUB`**.
   - Hold **`A + L1 + Down`** (`Z + Q + Down`) twice to drop the note two octaves to **`C-2`**.
   - Move to step **`03`**, tap **`A`**, then hold **`A + Up`** 3 times to set **`D#2`**.
   - Move to step **`06`**, tap **`A`** -> set **`C-2`**.
   - Move to step **`0A`**, tap **`A`** -> hold **`A + Up`** 7 times to set **`G-2`** (the fifth).
4. Use **`R2`** (`2`) to copy/assign this bass Chain across rows `01`, `02`, and `03` (or press **`X`** to clone it and transpose it up in the `CHAIN` pane using **`A + Left/Right`** on the `TSP` column).

---

## Step 4: Add Off-Beat Hi-Hats on `T3` & Arpeggio FX on `T4`

1. **Hi-Hats on `T3`:**
   - Press **`R1`** (`W`) to switch to **`T3`**, return to **`R00`** with **`L2`**, and **double-tap `A`** to create a new Chain/Phrase.
   - Enter `PHRASE` (`Y`), place notes on steps **`02`**, **`06`**, **`0A`**, and **`0E`**, and set their instrument to **`I03 HAT`** (`A + Left/Right`).
   - *Tip:* Leave row `00` empty on `T3` if you want the hi-hats to drop in on Bar 2 (`R01`–`R03`).
2. **Chiptune Arpeggio on `T4`:**
   - Press **`R1`** (`W`) to switch to **`T4`**, create a Phrase, and place a note on step **`00`** using **`I05 PULSE`**.
   - Press **`D-Pad Right`** 3 times to highlight the **`FX`** column.
   - Hold **`A + Up`** (`Z + Up`) to select **`ARP`**. It defaults to **`ARP 37`** (a minor chord arpeggio: `+0 / +3 / +7` semitones).

---

## Step 5: Sculpt Your Sounds (`DX-DX`, `SX-SX`, `SX`)

- **Instrument Studio & FX Tiles (`SELECT + Right` from `DX` -> `DX-DX`):**
  - Switch between `I01`–`I08` with **`L1 / R1`** (`Q / W`).
  - Adjust **`VOLUME`**, **`DECAY`**, **`PITCH`**, and **`ROOT NOTE`** on the left, or press **`Y`** (`S`) to toggle the 4 **LSDJ FX Tiles** (`ARP`, `VIB`, `BND`, `PIT`, `CUT`, `RET`, `DLY`) on the right. Press **`X`** (`A`) to audition.
- **Mini-VST Oscillator (`SX-SX`):**
  - Navigate left twice from `CENTER` to design custom synths (`WAVE`, `FM`, `SUB`, `PITCH ENV`, `LP CUTOFF`, `DRIVE`) and export them as `.wav` with **`Y`**.
- **Sampler & WAV Browser (`SX`):**
  - Navigate left once from `CENTER` to load `.wav` files from `samples/`, trim `START`/`END`, run **Auto-Trim / Normalize**, or record via USB Mic (`X`).

---

## Step 6: Play, Mix, Save & Export (`CENTER`, `DOWN`, `UP`)

- **Play your Song:** Press **`START`** (`Enter`). *(From `DX`, `START` loops the current row; hold **`R1 + START`** to force full Song playback).*
- **Live Mute:** Press **`L3`** or **`SELECT + B`** anytime to mute/unmute the active track.
- **Mix & Export (`SELECT + Down` from `CENTER` -> `DOWN`):**
  - Balance track faders (`T1`–`T4` + `MST`) with **`A + Up/Down`**, mute with **`X`**, solo with **`Y`**.
  - Press **`L1 / R1`** to switch to **MASTERING & MIDI**: tweak **`SATURATOR`**, **`REVERB MIX`**, **`COMPRESSOR`**, and **`EXPORT LOOPS`**, then press **`A`** on **`EXPORT WAV`** or **`EXPORT MIDI`** to render your song into `projects/`.
- **Save & Resume (`UP`):**
  - Open **`UP` (SYSTEM MENU)** -> **`PROJECT SLOT`** -> use **`Left / Right`** to pick a slot (`01`–`08`), **`Y`** to rename your track, and **`X`** to save.
  - When you exit with **`SELECT + START`** (or **`SELECT + FN`**), GGrain automatically saves **`projects/autosave.json`** and resumes right where you left off on the next boot.