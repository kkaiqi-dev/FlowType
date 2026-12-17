"""Short-lived Win32 clipboard transaction for Ctrl+V in non-native editors."""
import ctypes as ct
from contextlib import contextmanager, suppress
from time import sleep

import pywintypes
import win32api
import win32clipboard as board
import win32con as key
import win32gui


@contextmanager
def _open():
    # EmptyClipboard with a null owner can make SetClipboardData fail.
    hwnd = win32gui.CreateWindowEx(0, "STATIC", "", 0, 0, 0, 0, 0, key.HWND_MESSAGE, 0, 0, None)
    try:
        for attempt in range(8):
            try:
                board.OpenClipboard(hwnd)
                break
            except pywintypes.error:
                if attempt == 7:
                    raise
                sleep(0.01)
        try:
            yield
        finally:
            board.CloseClipboard()
    finally:
        win32gui.DestroyWindow(hwnd)


def windows_text(text):
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


def copy_text(text):
    """Deliberate clipboard-only delivery, including recovered recordings."""
    if not text or "\0" in text:
        return False
    try:
        with _open():
            board.EmptyClipboard()
            board.SetClipboardText(windows_text(text), key.CF_UNICODETEXT)
        return True
    except (pywintypes.error, OSError):
        return False


def _snapshot():
    # Duplicate HGLOBAL bytes, never borrow handles across EmptyClipboard.
    # Windows synthesizes CF_BITMAP and legacy text from DIB and Unicode.
    formats = []
    fmt = 0
    while fmt := board.EnumClipboardFormats(fmt):
        formats.append(fmt)
    items = {}
    for fmt in formats:
        if fmt == key.CF_BITMAP and {key.CF_DIB, key.CF_DIBV5}.intersection(formats):
            continue
        if fmt in (key.CF_TEXT, key.CF_OEMTEXT) and key.CF_UNICODETEXT in formats:
            continue
        if fmt >= 0xC000 and board.GetClipboardFormatName(fmt) in ("DataObject", "Ole Private Data"):
            continue  # process-local OLE bookkeeping
        if fmt in (key.CF_BITMAP, key.CF_PALETTE, key.CF_METAFILEPICT, key.CF_ENHMETAFILE) or 0x80 <= fmt < 0xC000:
            raise OSError("Clipboard contains a non-copyable object")
        items[fmt] = board.GetGlobalMemory(board.GetClipboardDataHandle(fmt))
    if formats and not items:
        raise OSError("No transferable clipboard formats")
    return items


def _put_back(items):
    board.EmptyClipboard()
    for fmt, data in items.items():
        with suppress(pywintypes.error):
            board.SetClipboardData(fmt, data)


class StagedText:
    def __init__(self, text):
        self.marker = board.RegisterClipboardFormat("FlowType.Transient")
        with _open():
            self.items = _snapshot()
            board.EmptyClipboard()
            try:
                board.SetClipboardText(windows_text(text), key.CF_UNICODETEXT)
                for flag in ("CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"):
                    board.SetClipboardData(board.RegisterClipboardFormat(flag), bytes(4))
                board.SetClipboardData(self.marker, b"1")
            except Exception:
                _put_back(self.items)
                raise
        # Closing can itself synthesize other formats and advance the counter.
        self.sequence = board.GetClipboardSequenceNumber()

    def current(self):
        return (self.sequence == board.GetClipboardSequenceNumber()
                and board.IsClipboardFormatAvailable(self.marker))

    def restore(self):
        with _open():
            if self.current():
                _put_back(self.items)


class _Input(ct.Structure):
    # Windows x64 INPUT with the KEYBDINPUT union member, padded to MOUSEINPUT.
    _fields_ = [("type", ct.c_uint32), ("align", ct.c_uint32), ("key", ct.c_uint16),
                ("scan", ct.c_uint16), ("flags", ct.c_uint32), ("padding", ct.c_byte * 24)]


def modifiers_down():
    return any(win32api.GetAsyncKeyState(vk) & 0x8000 for vk in
               (key.VK_MENU, key.VK_SHIFT, key.VK_CONTROL, key.VK_LWIN, key.VK_RWIN))


def send_paste():
    if modifiers_down():
        return False
    keys = (key.VK_CONTROL, ord("V"), ord("V"), key.VK_CONTROL)
    inputs = (_Input * 4)(*[_Input(type=1, key=vk, flags=key.KEYEVENTF_KEYUP if i >= 2 else 0)
                            for i, vk in enumerate(keys)])
    return ct.windll.user32.SendInput(4, inputs, ct.sizeof(_Input)) == 4
