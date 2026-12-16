# -*- coding: utf-8 -*-
"""Программын ҮНДСЭН ЦОНХ ДОТОР нээгддэг цонх ба асуулт/мэдэгдэл.
   InAppWindow — тусдаа цонхны оронд бүтэн дэлгэцийн хуудас («← Буцах» товчтой)
   showinfo/askyesno/... — tkinter.messagebox-той ижил, гэхдээ цонх дотор карт хэлбэрээр."""
import tkinter as tk
from tkinter import messagebox as _tkmb

import customtkinter as ctk

CARD = "#1E2129"
CARD2 = "#262A34"
ACCENT = "#E4572E"
ACCENT_HOVER = "#C7431D"
TEXT_DIM = "#8B93A5"
BAR = "#101217"


def _font(size=13, weight="normal"):
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


# ------------------------------------------------------------------ дотоод цонх
_KEY_SKIP = ("Button", "Motion", "Configure", "Enter", "Leave", "Destroy", "Map", "Unmap",
             "MouseWheel", "Focus", "Visibility", "Expose")


def _stack(host):
    if not hasattr(host, "_inapp_stack"):
        host._inapp_stack = []
        host._inapp_keys = {}
    return host._inapp_stack


class InAppWindow(ctk.CTkFrame):
    """CTkToplevel-ийн оронд: үндсэн цонхыг бүтэн бүрхэж нээгдэнэ."""

    def __init__(self, master, fg_color="#0E0F13", **kw):
        host = master.winfo_toplevel()
        self._host = host
        self._close_cb = None
        super().__init__(host, fg_color=fg_color, corner_radius=0, **kw)
        bar = ctk.CTkFrame(self, height=46, fg_color=BAR, corner_radius=0)
        bar.pack(side="top", fill="x")
        bar.pack_propagate(False)
        ctk.CTkButton(bar, text="←  Буцах", width=110, height=32, fg_color=CARD2, hover_color="#323745",
                      font=_font(13, "bold"), command=self._back).pack(side="left", padx=12, pady=7)
        self._title = ctk.CTkLabel(bar, text="", font=_font(15, "bold"))
        self._title.pack(side="left", padx=8)
        st = _stack(host)
        if st:
            st[-1].place_forget()          # доорх цонхыг түр нууна
        st.append(self)
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.lift()

    # --- Toplevel-тэй нийцүүлэх
    def title(self, text=None):
        if text is not None:
            self._title.configure(text=text.replace("CineGo Студи — ", ""))
        return self._title.cget("text")

    def protocol(self, name, func=None):
        if name == "WM_DELETE_WINDOW":
            self._close_cb = func

    def geometry(self, *a, **k): pass
    def minsize(self, *a, **k): pass
    def maxsize(self, *a, **k): pass
    def resizable(self, *a, **k): pass
    def transient(self, *a, **k): pass
    def attributes(self, *a, **k): pass
    def iconbitmap(self, *a, **k): pass
    def after_idle_lift(self): self.lift()

    def grab_set(self): pass

    def focus_force(self):
        try:
            self.focus_set()
        except Exception:
            pass

    def _back(self):
        (self._close_cb or self.destroy)()

    def bind(self, sequence=None, func=None, add=None):
        if sequence and func and not any(s in sequence for s in _KEY_SKIP):
            return self._bind_key(sequence, func)
        return super().bind(sequence, func, add)

    def _bind_key(self, seq, func):
        host = self._host
        _stack(host)
        keys = host._inapp_keys
        if seq not in keys:
            keys[seq] = {}

            def dispatch(e, seq=seq):
                st = host._inapp_stack
                if not st:
                    return
                top = st[-1]
                fn = host._inapp_keys.get(seq, {}).get(top)
                if not fn:
                    return
                w = host.focus_get()
                if isinstance(w, (tk.Entry, tk.Text)) and "Control" not in seq:
                    return                  # бичиж байхад хоосон зай/сум хэрэглэхгүй
                return fn(e)
            host.bind(seq, dispatch, add="+")
        keys[seq][self] = func

    def destroy(self):
        host = self._host
        st = _stack(host)
        was_top = bool(st) and st[-1] is self
        if self in st:
            st.remove(self)
        for d in host._inapp_keys.values():
            d.pop(self, None)
        super().destroy()
        if was_top and st:
            st[-1].place(x=0, y=0, relwidth=1, relheight=1)
            st[-1].lift()


# ------------------------------------------------------------------ асуулт / мэдэгдэл
def _root(parent):
    try:
        r = parent.winfo_toplevel() if parent is not None else tk._default_root
        if r is not None and r.winfo_viewable():
            return r
    except Exception:
        pass
    return None


ICONS = {"info": ("ℹ", "#2F6FDB"), "warning": ("⚠", "#E8B04A"), "error": ("✖", "#E5484D"),
         "question": ("?", ACCENT), "input": ("✎", ACCENT)}


def _dialog(kind, title, message, buttons, parent=None, entry=None):
    """buttons: [(текст, утга, гол эсэх)]; entry: None эсвэл {"show":..,"initial":..}"""
    root = _root(parent)
    if root is None:
        return None, None
    icon, col = ICONS.get(kind, ICONS["info"])
    card = ctk.CTkFrame(root, fg_color=CARD, corner_radius=14, border_width=2, border_color=col)
    card.place(relx=0.5, rely=0.42, anchor="center")
    top = ctk.CTkFrame(card, fg_color="transparent")
    top.pack(fill="x", padx=22, pady=(18, 6))
    ctk.CTkLabel(top, text=icon, font=_font(22, "bold"), text_color=col, width=30).pack(side="left")
    ctk.CTkLabel(top, text=title or "", font=_font(16, "bold"), anchor="w").pack(side="left", padx=8)
    ctk.CTkLabel(card, text=message or "", font=_font(13), justify="left", anchor="w",
                 wraplength=460).pack(fill="x", padx=24, pady=(0, 12))
    var = tk.StringVar(value="")
    ent = None
    if entry is not None:
        ent = ctk.CTkEntry(card, width=420, height=36, font=_font(14), show=entry.get("show") or "")
        if entry.get("initial"):
            ent.insert(0, entry["initial"])
        ent.pack(padx=24, pady=(0, 12))
    row = ctk.CTkFrame(card, fg_color="transparent")
    row.pack(fill="x", padx=22, pady=(0, 18))
    result = {"v": None}

    def done(v):
        result["v"] = v
        var.set("x")
    default = None
    for text, val, main in reversed(buttons):
        b = ctk.CTkButton(row, text=text, width=110, height=34, font=_font(13, "bold" if main else "normal"),
                          fg_color=ACCENT if main else CARD2, hover_color=ACCENT_HOVER if main else "#323745",
                          command=lambda v=val: done(v))
        b.pack(side="right", padx=(8, 0))
        if main:
            default = val
    cancel = buttons[-1][1] if len(buttons) > 1 else buttons[0][1]
    saved = {q: root.bind(q) for q in ("<Return>", "<Escape>")}
    root.bind("<Return>", lambda e: done(default))
    root.bind("<Escape>", lambda e: done(cancel))
    card._inapp_buttons = {str(v): b for (t, v, m), b in zip(buttons, reversed(row.winfo_children()))}
    card.lift()
    try:
        card.grab_set()
    except Exception:
        pass
    (ent or card).focus_set()
    if ent:
        card.after(50, ent.focus_set)
    card.wait_variable(var)
    text = ent.get() if ent else None
    try:
        card.grab_release()
    except Exception:
        pass
    for q, scr in saved.items():
        root.bind(q, scr or "")
    card.destroy()
    return result["v"], text


def showinfo(title=None, message=None, parent=None, **kw):
    v, _ = _dialog("info", title, message, [("OK", "ok", True)], parent)
    if v is None and _root(parent) is None:
        return _tkmb.showinfo(title, message, **kw)
    return "ok"


def showwarning(title=None, message=None, parent=None, **kw):
    v, _ = _dialog("warning", title, message, [("OK", "ok", True)], parent)
    if v is None and _root(parent) is None:
        return _tkmb.showwarning(title, message, **kw)
    return "ok"


def showerror(title=None, message=None, parent=None, **kw):
    v, _ = _dialog("error", title, message, [("OK", "ok", True)], parent)
    if v is None and _root(parent) is None:
        return _tkmb.showerror(title, message, **kw)
    return "ok"


def askyesno(title=None, message=None, parent=None, **kw):
    if _root(parent) is None:
        return _tkmb.askyesno(title, message, **kw)
    v, _ = _dialog("question", title, message, [("Тийм", True, True), ("Үгүй", False, False)], parent)
    return bool(v)


def askokcancel(title=None, message=None, parent=None, **kw):
    if _root(parent) is None:
        return _tkmb.askokcancel(title, message, **kw)
    v, _ = _dialog("question", title, message, [("OK", True, True), ("Болих", False, False)], parent)
    return bool(v)


def askyesnocancel(title=None, message=None, parent=None, **kw):
    if _root(parent) is None:
        return _tkmb.askyesnocancel(title, message, **kw)
    v, _ = _dialog("question", title, message,
                   [("Тийм", True, True), ("Үгүй", False, False), ("Болих", None, False)], parent)
    return v


def askstring(title=None, prompt=None, parent=None, show=None, initial=""):
    if _root(parent) is None:
        from tkinter import simpledialog
        return simpledialog.askstring(title, prompt, show=show, initialvalue=initial)
    v, text = _dialog("input", title, prompt, [("OK", "ok", True), ("Болих", None, False)], parent,
                      entry={"show": show, "initial": initial})
    return text if v == "ok" else None
