# -*- coding: utf-8 -*-
"""Windows дээр Tkinter монгол гарны Ү, Ө үсгийг «?» болгодог алдааг засна.

Шалтгаан: Tk товчлуурын тэмдэгтийг системийн хуучин кодын хуудсаар (cp1251)
хувиргадаг, тэнд Ү/Ө байхгүй тул «?» болдог. Энд «?» орж ирсэн үед Windows-оос
жинхэнэ тэмдэгтийг (ToUnicodeEx) асууж, «?»-г зөв үсгээр солино."""

import sys
import tkinter as tk

WIN = sys.platform == "win32"

# Монгол (кирилл) гарын байрлал: O товч = ү, F товч = ө
FALLBACK = {0x4F: ("ү", "Ү"), 0x46: ("ө", "Ө")}


def _real_char(keycode):
    try:
        import ctypes
        u = ctypes.windll.user32
        state = (ctypes.c_ubyte * 256)()
        u.GetKeyboardState(state)
        hkl = u.GetKeyboardLayout(0)
        buf = ctypes.create_unicode_buffer(8)
        n = u.ToUnicodeEx(keycode, u.MapVirtualKeyW(keycode, 0), state, buf, 8, 0, hkl)
        if n == 1 and buf.value and buf.value != "?":
            return buf.value
        if (hkl & 0xFFFF) == 0x0450 and keycode in FALLBACK:   # 0x0450 = монгол
            shift = bool(state[0x10] & 0x80) ^ bool(state[0x14] & 0x01)
            return FALLBACK[keycode][1 if shift else 0]
    except Exception:
        pass
    return None


def _fix(event):
    if event.char != "?":
        return
    w = event.widget
    ch = _real_char(event.keycode)
    if not ch:
        return
    try:
        if isinstance(w, tk.Text):
            if w.get("insert-1c", "insert") == "?":
                w.delete("insert-1c", "insert")
                w.insert("insert", ch)
        elif isinstance(w, tk.Entry):
            i = w.index("insert")
            if i > 0 and w.get()[i - 1] == "?":
                w.delete(i - 1)
                w.insert(i - 1, ch)
                w.icursor(i)
    except tk.TclError:
        pass


def install(root):
    """Програмын бүх бичих талбарт нэг дор идэвхжүүлнэ."""
    if WIN:
        root.bind_all("<KeyPress>", _fix, add="+")

