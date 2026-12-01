import os
import shutil
import zipfile

CORE_FILES = (
    "main.py",
    "core_state.py",
    "core_input.py",
    "core_audio.py",
    "ui_core.py",
    "hardware_io.py",
    "room_center.py",
    "room_tracker.py",
    "room_system.py",
    "room_inst.py",
    "room_osc.py",
    "room_sampler.py",
    "room_master.py",
    "AGENTS.md",
    "ARCHITECTURE.md",
    "ROADMAP.md",
)

SAMPLE_SUBDIRS = (
    "base waveform",
    "bass",
    "hats",
    "kick",
    "mic",
    "noises",
    "other",
    "pads",
    "percussions",
    "snares",
)


def build_knulli_release(base_dir=None):
    base_dir = base_dir or os.path.dirname(os.path.abspath(__file__))
    dist_dir = os.path.join(base_dir, "dist")
    stage_root = os.path.join(dist_dir, "GGrain_KNULLI")
    app_dir = os.path.join(stage_root, "GGrain")
    zip_path = os.path.join(dist_dir, "GGrain_v2.0_KNULLI.zip")

    if os.path.isdir(stage_root):
        shutil.rmtree(stage_root)
    os.makedirs(app_dir, exist_ok=True)

    # Copia i moduli core/room v2.0 (esclude _legacy_v1/ e __pycache__/)
    for fname in CORE_FILES:
        src = os.path.join(base_dir, fname)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(app_dir, fname))

    # GGrain.sh con fine riga Unix (LF) sia in root port che in app_dir
    sh_src = os.path.join(base_dir, "GGrain.sh")
    with open(sh_src, "rb") as f:
        sh_bytes = f.read().replace(b"\r\n", b"\n")
    for dst_sh in (os.path.join(stage_root, "GGrain.sh"), os.path.join(app_dir, "GGrain.sh")):
        with open(dst_sh, "wb") as f:
            f.write(sh_bytes)

    # Cartella projects/ vuota per avvio pulito su Demo Groove
    os.makedirs(os.path.join(app_dir, "projects"), exist_ok=True)

    # Struttura samples/ con eventuali WAV presenti (esclusi file di test _smoke_*)
    samples_src = os.path.join(base_dir, "samples")
    samples_dst = os.path.join(app_dir, "samples")
    for sub in SAMPLE_SUBDIRS:
        os.makedirs(os.path.join(samples_dst, sub), exist_ok=True)
    if os.path.isdir(samples_src):
        for dirpath, _, filenames in os.walk(samples_src):
            rel_dir = os.path.relpath(dirpath, samples_src)
            for fn in filenames:
                if fn.lower().endswith(".wav") and not fn.startswith("_smoke_"):
                    out_sub = os.path.join(samples_dst, rel_dir) if rel_dir != "." else samples_dst
                    os.makedirs(out_sub, exist_ok=True)
                    shutil.copy2(os.path.join(dirpath, fn), os.path.join(out_sub, fn))

    # Istruzioni sintetiche deploy KNULLI
    readme_txt = (
        "GGrain v2.0 - Deploy R36S (KNULLI / EmulationStation)\n"
        "===================================================\n"
        "1. Copia GGrain.sh in /userdata/roms/ports/GGrain.sh\n"
        "2. Copia la cartella GGrain/ in /userdata/roms/ports/GGrain/\n"
        "3. Verifica permessi su console (se necessario): chmod +x /userdata/roms/ports/GGrain.sh\n"
        "4. Avvia GGrain da Ports.\n"
    )
    with open(os.path.join(stage_root, "DEPLOY_KNULLI.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(readme_txt)

    # Archivia pacchetto ZIP con permessi eseguibili sul .sh
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for dirpath, _, filenames in os.walk(stage_root):
            for fn in sorted(filenames):
                full = os.path.join(dirpath, fn)
                arcname = os.path.relpath(full, stage_root).replace("\\", "/")
                zinfo = zipfile.ZipInfo(arcname)
                zinfo.create_system = 3  # Unix permissions
                mode = 0o755 if fn.endswith(".sh") else 0o644
                zinfo.external_attr = (mode & 0xFFFF) << 16
                with open(full, "rb") as src_f:
                    zf.writestr(zinfo, src_f.read(), compress_type=zipfile.ZIP_DEFLATED)

    return stage_root, zip_path


if __name__ == "__main__":
    stage, zpath = build_knulli_release()
    print("RELEASE READY:", stage)
    print("ZIP READY:", zpath)
