# -*- coding: utf-8 -*-
"""CineGo Студи — нэг орох цэг (portable exe-д зориулсан).
  CineGo Studi.exe            → цонхтой программ
  CineGo Studi.exe --dub ...  → дубляж (kino_dub.py)
  CineGo Studi.exe --tools ...→ трейлер/постер/лого/огтлох (cinego_tools.py)
  CineGo Studi.exe --edge ... → Edge TTS (жишээ дуу)"""
import os
import sys


def _setup_path():
    base = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    extra = [os.path.join(base, "bin"), base, getattr(sys, "_MEIPASS", base)]
    os.environ["PATH"] = os.pathsep.join(extra + [os.environ.get("PATH", "")])
    vlc_dir = os.path.join(base, "vlc")
    if os.path.isdir(vlc_dir):
        os.environ.setdefault("PYTHON_VLC_LIB_PATH", os.path.join(vlc_dir, "libvlc.dll"))
        os.environ.setdefault("PYTHON_VLC_MODULE_PATH", os.path.join(vlc_dir, "plugins"))
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(vlc_dir)
    # --noconsole үед stdout/stderr байхгүй байж болно
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def edge_cli(argv):
    """edge-tts-ийн CLI-тэй ижил: --voice --pitch= --rate= --volume= --text --write-media"""
    import argparse
    import asyncio
    import edge_tts
    ap = argparse.ArgumentParser(prog="edge")
    ap.add_argument("--voice", required=True)
    ap.add_argument("--pitch", default="+0Hz")
    ap.add_argument("--rate", default="+0%")
    ap.add_argument("--volume", default="+0%")
    ap.add_argument("--text", required=True)
    ap.add_argument("--write-media", required=True)
    a = ap.parse_args(argv)
    asyncio.run(edge_tts.Communicate(a.text, a.voice, rate=a.rate, pitch=a.pitch,
                                     volume=a.volume).save(a.write_media))


def run():
    _setup_path()
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "--dub":
        sys.argv = ["kino_dub"] + sys.argv[2:]
        import kino_dub
        kino_dub.cli()
    elif mode == "--tools":
        sys.argv = ["cinego_tools"] + sys.argv[2:]
        import cinego_tools
        cinego_tools.cli()
    elif mode == "--edge":
        edge_cli(sys.argv[2:])
    else:
        import kino_dub_gui
        kino_dub_gui.App().mainloop()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    run()
