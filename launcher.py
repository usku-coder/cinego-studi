# -*- coding: utf-8 -*-
"""CineGo Studi.exe — kino_dub_gui.py-г хар цонхгүй нээнэ."""
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
gui = os.path.join(here, "kino_dub_gui.py")
try:
    subprocess.Popen(["pyw", "-3.11", gui], cwd=here, creationflags=0x08000000)
except FileNotFoundError:
    import ctypes
    ctypes.windll.user32.MessageBoxW(0, "Python 3.11 олдсонгүй. Эхлээд install.bat-ийг ажиллуулна уу.",
                                     "CineGo Studi", 0x10)
