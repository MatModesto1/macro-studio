"""Camada Win32 via ctypes para cliques, scroll do mouse, arrasto, teclado e monitores."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass

from macro_studio.models import ClickType, MouseButton, ScrollDirection

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800

WHEEL_DELTA = 120
KEYEVENTF_KEYUP = 0x0002

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

GA_ROOT = 2

WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_RBUTTONDBLCLK = 0x0206
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MBUTTONDBLCLK = 0x0209
WM_MOUSEWHEEL = 0x020A

MK_LBUTTON = 0x0001
MK_RBUTTON = 0x0002
MK_MBUTTON = 0x0010

VK_ESCAPE = 0x1B

MODIFIER_ORDER = ("CTRL", "ALT", "SHIFT")

MODIFIER_VKS: dict[str, int] = {
    "CTRL": 0x11,
    "CONTROL": 0x11,
    "ALT": 0x12,
    "MENU": 0x12,
    "SHIFT": 0x10,
}

VK_MAP: dict[str, int] = {
    **{f"F{i}": 0x70 + (i - 1) for i in range(1, 13)},
    **{chr(code): code for code in range(ord("A"), ord("Z") + 1)},
    **{str(i): 0x30 + i for i in range(10)},
    **{f"NUM{i}": 0x60 + i for i in range(10)},
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "ESC": VK_ESCAPE,
    "ESCAPE": VK_ESCAPE,
    "SPACE": 0x20,
    "TAB": 0x09,
    "BACKSPACE": 0x08,
    "UP": 0x26,
    "DOWN": 0x28,
    "LEFT": 0x25,
    "RIGHT": 0x27,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PRIOR": 0x21,
    "PAGEDOWN": 0x22,
    "NEXT": 0x22,
    "PAUSE": 0x13,
    "CAPSLOCK": 0x14,
}

SUPPORTED_KEY_NAMES = [
    "ENTER",
    "SPACE",
    "TAB",
    "ESC",
    "BACKSPACE",
    "UP",
    "DOWN",
    "LEFT",
    "RIGHT",
    *[f"F{i}" for i in range(1, 13)],
    *[chr(code) for code in range(ord("A"), ord("Z") + 1)],
    *[str(i) for i in range(10)],
    "INSERT",
    "DELETE",
    "HOME",
    "END",
    "PAGEUP",
    "PAGEDOWN",
]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUTUNION),
    ]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


@dataclass(frozen=True)
class MonitorInfo:
    """Representa um monitor conectado e sua área em coordenadas virtuais."""

    device: str
    index: int
    is_primary: bool
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        return (self.left, self.top, self.right, self.bottom)

    @property
    def label(self) -> str:
        suffix = " — Principal" if self.is_primary else ""
        return f"Monitor {self.index}{suffix} ({self.width}x{self.height})"

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


@dataclass(frozen=True)
class WindowInfo:
    """Representa uma janela Win32 capturada para automação em segundo plano."""

    hwnd: int
    title: str
    class_name: str


_user32 = ctypes.windll.user32

# Assinaturas explícitas para evitar truncamento de HWND/LPARAM em Python 64-bit.
_user32.WindowFromPoint.argtypes = [wintypes.POINT]
_user32.WindowFromPoint.restype = wintypes.HWND

_user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetAncestor.restype = wintypes.HWND

_user32.IsWindow.argtypes = [wintypes.HWND]
_user32.IsWindow.restype = wintypes.BOOL

_user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
_user32.ScreenToClient.restype = wintypes.BOOL

_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.GetWindowRect.restype = wintypes.BOOL

_user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
_user32.GetWindowTextLengthW.restype = ctypes.c_int

_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.restype = ctypes.c_int

_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetClassNameW.restype = ctypes.c_int

_user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.PostMessageW.restype = wintypes.BOOL

_MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL,
    wintypes.HMONITOR,
    wintypes.HDC,
    ctypes.POINTER(wintypes.RECT),
    wintypes.LPARAM,
)


def enable_dpi_awareness() -> None:
    """Ativa DPI awareness para coordenadas exatas em monitores com escala."""
    try:
        shcore = ctypes.windll.shcore
        try:
            shcore.SetProcessDpiAwareness(2)
            return
        except Exception:
            shcore.SetProcessDpiAwareness(1)
            return
    except Exception:
        pass
    try:
        _user32.SetProcessDPIAware()
    except Exception:
        pass


def get_cursor_pos() -> tuple[int, int]:
    point = wintypes.POINT()
    if not _user32.GetCursorPos(ctypes.byref(point)):
        return (0, 0)
    return (int(point.x), int(point.y))


def set_cursor_pos(x: int, y: int) -> bool:
    return bool(_user32.SetCursorPos(int(x), int(y)))


def get_virtual_screen_rect() -> tuple[int, int, int, int]:
    """Retorna (x, y, largura, altura) cobrindo todos os monitores."""
    x = int(_user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
    y = int(_user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
    w = int(_user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
    h = int(_user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
    return (x, y, max(1, w), max(1, h))


def list_monitors() -> list[MonitorInfo]:
    """Lista os monitores conectados ordenados com o principal primeiro."""
    raw_items: list[tuple[str, bool, int, int, int, int]] = []

    def _callback(hmon: wintypes.HMONITOR, _hdc: wintypes.HDC, _lprect: object, _lparam: wintypes.LPARAM) -> bool:
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if _user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            rect = info.rcMonitor
            raw_items.append(
                (
                    str(info.szDevice),
                    bool(info.dwFlags & 1),
                    int(rect.left),
                    int(rect.top),
                    int(rect.right),
                    int(rect.bottom),
                )
            )
        return True

    cb = _MONITORENUMPROC(_callback)
    _user32.EnumDisplayMonitors(0, 0, cb, 0)

    raw_items.sort(key=lambda item: (0 if item[1] else 1, item[2], item[3]))
    return [
        MonitorInfo(
            device=device,
            index=idx,
            is_primary=is_primary,
            left=left,
            top=top,
            right=right,
            bottom=bottom,
        )
        for idx, (device, is_primary, left, top, right, bottom) in enumerate(raw_items, start=1)
    ]


def get_monitor_by_device(
    device: str,
    monitors: list[MonitorInfo] | None = None,
) -> MonitorInfo | None:
    if not device:
        return None
    items = monitors if monitors is not None else list_monitors()
    for mon in items:
        if mon.device == device:
            return mon
    return None


def find_monitor_for_point(
    x: int,
    y: int,
    monitors: list[MonitorInfo] | None = None,
) -> MonitorInfo | None:
    items = monitors if monitors is not None else list_monitors()
    for mon in items:
        if mon.contains(x, y):
            return mon
    return None


def wheel_delta_to_dword(delta: int) -> int:
    """Converte delta assinado da roda do mouse para DWORD sem sinal de 32 bits."""
    return int(delta) & 0xFFFFFFFF


def make_lparam(x: int, y: int) -> int:
    """Empacota coordenadas (x, y) de 16 bits com sinal em LPARAM."""
    return ((int(y) & 0xFFFF) << 16) | (int(x) & 0xFFFF)


def make_wheel_wparam(delta: int, keys: int = 0) -> int:
    """Empacota delta da roda e flags de teclas no WPARAM de WM_MOUSEWHEEL."""
    return ((int(delta) & 0xFFFF) << 16) | (int(keys) & 0xFFFF)


def _read_window_text(hwnd: int) -> str:
    hwnd_arg = wintypes.HWND(int(hwnd))
    length = _user32.GetWindowTextLengthW(hwnd_arg)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    _user32.GetWindowTextW(hwnd_arg, buf, length + 1)
    return buf.value.strip()


def _read_class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(wintypes.HWND(int(hwnd)), buf, 256)
    return buf.value.strip()


def is_window_valid(hwnd: int) -> bool:
    """Retorna True se o handle Win32 da janela ainda existir."""
    if not hwnd or int(hwnd) <= 0:
        return False
    return bool(_user32.IsWindow(wintypes.HWND(int(hwnd))))


def get_window_at_point(x: int, y: int) -> WindowInfo | None:
    """Identifica a janela sob a coordenada absoluta (x, y)."""
    hwnd_raw = _user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    if not hwnd_raw:
        return None
    hwnd = int(hwnd_raw)
    if not is_window_valid(hwnd):
        return None

    root_raw = _user32.GetAncestor(wintypes.HWND(hwnd), GA_ROOT)
    root_hwnd = int(root_raw) if root_raw else hwnd
    title = _read_window_text(root_hwnd) or _read_window_text(hwnd)
    class_name = _read_class_name(hwnd)
    if not title:
        title = class_name or f"Janela #{hwnd}"

    return WindowInfo(hwnd=hwnd, title=title, class_name=class_name)


def screen_to_client(hwnd: int, screen_x: int, screen_y: int) -> tuple[int, int] | None:
    """Converte coordenadas de tela para coordenadas internas (client) da janela."""
    if not is_window_valid(hwnd):
        return None
    pt = wintypes.POINT(int(screen_x), int(screen_y))
    if not _user32.ScreenToClient(wintypes.HWND(int(hwnd)), ctypes.byref(pt)):
        return None
    return (int(pt.x), int(pt.y))


def get_window_center(hwnd: int) -> tuple[int, int] | None:
    """Retorna o centro aproximado em coordenadas de tela da janela alvo."""
    if not is_window_valid(hwnd):
        return None
    rect = wintypes.RECT()
    if not _user32.GetWindowRect(wintypes.HWND(int(hwnd)), ctypes.byref(rect)):
        return None
    return (int((rect.left + rect.right) // 2), int((rect.top + rect.bottom) // 2))


def _button_flags(button: MouseButton) -> tuple[int, int]:
    if button == MouseButton.RIGHT:
        return (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP)
    if button == MouseButton.MIDDLE:
        return (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP)
    return (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP)


def _button_messages(button: MouseButton) -> tuple[int, int, int, int]:
    if button == MouseButton.RIGHT:
        return (WM_RBUTTONDOWN, WM_RBUTTONUP, WM_RBUTTONDBLCLK, MK_RBUTTON)
    if button == MouseButton.MIDDLE:
        return (WM_MBUTTONDOWN, WM_MBUTTONUP, WM_MBUTTONDBLCLK, MK_MBUTTON)
    return (WM_LBUTTONDOWN, WM_LBUTTONUP, WM_LBUTTONDBLCLK, MK_LBUTTON)


def send_click(
    x: int,
    y: int,
    button: MouseButton = MouseButton.LEFT,
    click_type: ClickType = ClickType.SINGLE,
) -> None:
    """Move o cursor para (x, y) e executa clique simples ou duplo."""
    set_cursor_pos(x, y)
    time.sleep(0.01)
    down_flag, up_flag = _button_flags(button)
    repeats = 2 if click_type == ClickType.DOUBLE else 1

    for idx in range(repeats):
        down_in = INPUT(type=INPUT_MOUSE)
        down_in.union.mi = MOUSEINPUT(dwFlags=down_flag)
        up_in = INPUT(type=INPUT_MOUSE)
        up_in.union.mi = MOUSEINPUT(dwFlags=up_flag)
        pair = (INPUT * 2)(down_in, up_in)
        _user32.SendInput(2, pair, ctypes.sizeof(INPUT))
        if idx + 1 < repeats:
            time.sleep(0.02)


def send_scroll(
    direction: ScrollDirection,
    clicks: int = 5,
    x: int | None = None,
    y: int | None = None,
) -> None:
    """Executa rolagem vertical do mouse via MOUSEEVENTF_WHEEL."""
    if x is not None and y is not None:
        set_cursor_pos(x, y)
        time.sleep(0.01)

    step_delta = WHEEL_DELTA if direction == ScrollDirection.UP else -WHEEL_DELTA
    mouse_data = wheel_delta_to_dword(step_delta)
    total_notches = max(1, int(clicks))

    for idx in range(total_notches):
        wheel_in = INPUT(type=INPUT_MOUSE)
        wheel_in.union.mi = MOUSEINPUT(mouseData=mouse_data, dwFlags=MOUSEEVENTF_WHEEL)
        _user32.SendInput(1, ctypes.byref(wheel_in), ctypes.sizeof(INPUT))
        if idx + 1 < total_notches:
            time.sleep(0.02)


def send_drag(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    duration_ms: int = 300,
    button: MouseButton = MouseButton.LEFT,
) -> None:
    """Arrasta o mouse suavemente de (x1, y1) até (x2, y2)."""
    down_flag, up_flag = _button_flags(button)
    set_cursor_pos(x1, y1)
    time.sleep(0.02)

    down_in = INPUT(type=INPUT_MOUSE)
    down_in.union.mi = MOUSEINPUT(dwFlags=down_flag)
    _user32.SendInput(1, ctypes.byref(down_in), ctypes.sizeof(INPUT))

    steps = max(5, min(40, int(duration_ms // 15)))
    step_sleep = max(0.005, (duration_ms / 1000.0) / steps)
    for i in range(1, steps + 1):
        ratio = i / steps
        cx = int(round(x1 + (x2 - x1) * ratio))
        cy = int(round(y1 + (y2 - y1) * ratio))
        set_cursor_pos(cx, cy)
        time.sleep(step_sleep)

    up_in = INPUT(type=INPUT_MOUSE)
    up_in.union.mi = MOUSEINPUT(dwFlags=up_flag)
    _user32.SendInput(1, ctypes.byref(up_in), ctypes.sizeof(INPUT))


def send_key(key_name: str) -> None:
    """Pressiona e solta uma tecla virtual do Windows."""
    clean = str(key_name or "").strip().upper()
    if clean not in VK_MAP:
        raise ValueError(f"Tecla não suportada: {key_name}")
    vk = VK_MAP[clean]

    down_in = INPUT(type=INPUT_KEYBOARD)
    down_in.union.ki = KEYBDINPUT(wVk=vk)
    up_in = INPUT(type=INPUT_KEYBOARD)
    up_in.union.ki = KEYBDINPUT(wVk=vk, dwFlags=KEYEVENTF_KEYUP)
    pair = (INPUT * 2)(down_in, up_in)
    _user32.SendInput(2, pair, ctypes.sizeof(INPUT))


def send_background_click(
    hwnd: int,
    screen_x: int,
    screen_y: int,
    button: MouseButton = MouseButton.LEFT,
    click_type: ClickType = ClickType.SINGLE,
) -> bool:
    """Envia clique diretamente para a janela via PostMessageW sem mover o cursor."""
    client = screen_to_client(hwnd, screen_x, screen_y)
    if client is None:
        return False

    hwnd_arg = wintypes.HWND(int(hwnd))
    lparam = wintypes.LPARAM(make_lparam(client[0], client[1]))
    down_msg, up_msg, dbl_msg, mk_flag = _button_messages(button)
    repeats = 2 if click_type == ClickType.DOUBLE else 1

    _user32.PostMessageW(hwnd_arg, WM_MOUSEMOVE, 0, lparam)
    for idx in range(repeats):
        press_msg = down_msg if idx == 0 else dbl_msg
        ok_down = _user32.PostMessageW(hwnd_arg, press_msg, mk_flag, lparam)
        ok_up = _user32.PostMessageW(hwnd_arg, up_msg, 0, lparam)
        if not ok_down and not ok_up:
            return False
        if idx + 1 < repeats:
            time.sleep(0.015)
    return True


def send_background_scroll(
    hwnd: int,
    direction: ScrollDirection,
    clicks: int = 5,
    screen_x: int | None = None,
    screen_y: int | None = None,
) -> bool:
    """Envia rolagem vertical diretamente para a janela via WM_MOUSEWHEEL."""
    if not is_window_valid(hwnd):
        return False

    if screen_x is None or screen_y is None:
        center = get_window_center(hwnd)
        if center is None:
            return False
        sx, sy = center
    else:
        sx, sy = int(screen_x), int(screen_y)

    client = screen_to_client(hwnd, sx, sy)
    if client is None:
        return False

    hwnd_arg = wintypes.HWND(int(hwnd))
    client_lparam = wintypes.LPARAM(make_lparam(client[0], client[1]))
    # Pela especificação Win32, WM_MOUSEWHEEL recebe coordenadas de tela em lParam.
    wheel_lparam = wintypes.LPARAM(make_lparam(sx, sy))
    delta = WHEEL_DELTA if direction == ScrollDirection.UP else -WHEEL_DELTA
    wheel_wparam = wintypes.WPARAM(make_wheel_wparam(delta))
    total_notches = max(1, int(clicks))

    _user32.PostMessageW(hwnd_arg, WM_MOUSEMOVE, 0, client_lparam)
    for idx in range(total_notches):
        if not _user32.PostMessageW(hwnd_arg, WM_MOUSEWHEEL, wheel_wparam, wheel_lparam):
            return False
        if idx + 1 < total_notches:
            time.sleep(0.02)
    return True


def send_background_drag(
    hwnd: int,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    duration_ms: int = 300,
    button: MouseButton = MouseButton.LEFT,
) -> bool:
    """Envia arrasto virtual para a janela sem mover o cursor físico."""
    c1 = screen_to_client(hwnd, x1, y1)
    c2 = screen_to_client(hwnd, x2, y2)
    if c1 is None or c2 is None:
        return False

    hwnd_arg = wintypes.HWND(int(hwnd))
    down_msg, up_msg, _dbl_msg, mk_flag = _button_messages(button)

    start_lp = wintypes.LPARAM(make_lparam(c1[0], c1[1]))
    _user32.PostMessageW(hwnd_arg, WM_MOUSEMOVE, 0, start_lp)
    if not _user32.PostMessageW(hwnd_arg, down_msg, mk_flag, start_lp):
        return False

    steps = max(4, min(20, int(duration_ms // 20)))
    step_sleep = max(0.005, (duration_ms / 1000.0) / steps)
    for i in range(1, steps + 1):
        ratio = i / steps
        cx = int(round(c1[0] + (c2[0] - c1[0]) * ratio))
        cy = int(round(c1[1] + (c2[1] - c1[1]) * ratio))
        _user32.PostMessageW(hwnd_arg, WM_MOUSEMOVE, mk_flag, wintypes.LPARAM(make_lparam(cx, cy)))
        time.sleep(step_sleep)

    end_lp = wintypes.LPARAM(make_lparam(c2[0], c2[1]))
    return bool(_user32.PostMessageW(hwnd_arg, up_msg, 0, end_lp))


def send_background_key(hwnd: int, key_name: str) -> bool:
    """Envia pressionamento de tecla para a janela via PostMessageW."""
    if not is_window_valid(hwnd):
        return False
    clean = str(key_name or "").strip().upper()
    if clean not in VK_MAP:
        raise ValueError(f"Tecla não suportada: {key_name}")
    vk = VK_MAP[clean]
    hwnd_arg = wintypes.HWND(int(hwnd))
    ok_down = _user32.PostMessageW(hwnd_arg, WM_KEYDOWN, vk, 0)
    time.sleep(0.015)
    ok_up = _user32.PostMessageW(hwnd_arg, WM_KEYUP, vk, 0)
    return bool(ok_down or ok_up)


def format_hotkey(modifiers: list[str] | set[str] | tuple[str, ...], key_name: str) -> str:
    normalized_mods: set[str] = set()
    for mod in modifiers:
        token = mod.strip().upper()
        if token in {"CONTROL", "CTRL"}:
            normalized_mods.add("CTRL")
        elif token in {"ALT", "MENU"}:
            normalized_mods.add("ALT")
        elif token == "SHIFT":
            normalized_mods.add("SHIFT")
        elif token:
            raise ValueError(f"Modificador inválido: {mod}")

    clean_key = key_name.strip().upper()
    if clean_key == "PRIOR":
        clean_key = "PAGEUP"
    elif clean_key == "NEXT":
        clean_key = "PAGEDOWN"
    elif clean_key == "ESCAPE":
        clean_key = "ESC"

    if clean_key not in VK_MAP:
        raise ValueError(f"Tecla de atalho não suportada: {key_name}")

    ordered_mods = [m for m in MODIFIER_ORDER if m in normalized_mods]
    return "+".join([*ordered_mods, clean_key])


def parse_hotkey(hotkey_str: str) -> tuple[list[int], int]:
    if not isinstance(hotkey_str, str) or not hotkey_str.strip():
        raise ValueError("Atalho vazio.")

    parts = [part.strip().upper() for part in hotkey_str.split("+") if part.strip()]
    if not parts:
        raise ValueError("Atalho inválido.")

    *mod_parts, key_part = parts
    mod_vks: list[int] = []
    seen_mods: set[int] = set()
    for mod in mod_parts:
        if mod not in MODIFIER_VKS:
            raise ValueError(f"Modificador inválido no atalho: {mod}")
        vk = MODIFIER_VKS[mod]
        if vk not in seen_mods:
            seen_mods.add(vk)
            mod_vks.append(vk)

    if key_part not in VK_MAP:
        raise ValueError(f"Tecla inválida no atalho: {key_part}")

    return (mod_vks, VK_MAP[key_part])


def is_vk_pressed(vk: int) -> bool:
    return (_user32.GetAsyncKeyState(int(vk)) & 0x8000) != 0


def is_hotkey_pressed(hotkey_str: str) -> bool:
    try:
        mod_vks, main_vk = parse_hotkey(hotkey_str)
    except ValueError:
        return False
    if not is_vk_pressed(main_vk):
        return False
    return all(is_vk_pressed(mod_vk) for mod_vk in mod_vks)


class Win32IOBackend:
    """Backend padrão Win32 injetado na MacroEngine."""

    def get_cursor_pos(self) -> tuple[int, int]:
        return get_cursor_pos()

    def list_monitors(self) -> list[MonitorInfo]:
        return list_monitors()

    def send_click(
        self,
        x: int,
        y: int,
        button: MouseButton = MouseButton.LEFT,
        click_type: ClickType = ClickType.SINGLE,
    ) -> None:
        send_click(x, y, button=button, click_type=click_type)

    def send_scroll(
        self,
        direction: ScrollDirection,
        clicks: int = 5,
        x: int | None = None,
        y: int | None = None,
    ) -> None:
        send_scroll(direction, clicks=clicks, x=x, y=y)

    def send_drag(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
        button: MouseButton = MouseButton.LEFT,
    ) -> None:
        send_drag(x1, y1, x2, y2, duration_ms=duration_ms, button=button)

    def send_key(self, key_name: str) -> None:
        send_key(key_name)

    def is_window_valid(self, hwnd: int) -> bool:
        return is_window_valid(hwnd)

    def get_window_at_point(self, x: int, y: int) -> WindowInfo | None:
        return get_window_at_point(x, y)

    def send_background_click(
        self,
        hwnd: int,
        screen_x: int,
        screen_y: int,
        button: MouseButton = MouseButton.LEFT,
        click_type: ClickType = ClickType.SINGLE,
    ) -> bool:
        return send_background_click(hwnd, screen_x, screen_y, button=button, click_type=click_type)

    def send_background_scroll(
        self,
        hwnd: int,
        direction: ScrollDirection,
        clicks: int = 5,
        screen_x: int | None = None,
        screen_y: int | None = None,
    ) -> bool:
        return send_background_scroll(hwnd, direction, clicks=clicks, screen_x=screen_x, screen_y=screen_y)

    def send_background_drag(
        self,
        hwnd: int,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
        button: MouseButton = MouseButton.LEFT,
    ) -> bool:
        return send_background_drag(hwnd, x1, y1, x2, y2, duration_ms=duration_ms, button=button)

    def send_background_key(self, hwnd: int, key_name: str) -> bool:
        return send_background_key(hwnd, key_name)

    def is_vk_pressed(self, vk: int) -> bool:
        return is_vk_pressed(vk)

    def is_hotkey_pressed(self, hotkey_str: str) -> bool:
        return is_hotkey_pressed(hotkey_str)
