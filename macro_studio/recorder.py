"""Gravador global de ações de mouse (clique, arrasto, scroll) e teclado."""

from __future__ import annotations

import math
import threading
import time
from typing import Callable

from pynput import keyboard, mouse

from macro_studio.models import MacroStep, MouseButton, ScrollDirection, StepType


def _pynput_button_to_enum(button: object) -> MouseButton:
    name = getattr(button, "name", str(button)).lower()
    if "right" in name:
        return MouseButton.RIGHT
    if "middle" in name:
        return MouseButton.MIDDLE
    return MouseButton.LEFT


def _pynput_key_to_name(key: object) -> str | None:
    char = getattr(key, "char", None)
    if isinstance(char, str) and len(char) == 1:
        upper = char.upper()
        if ("A" <= upper <= "Z") or ("0" <= upper <= "9"):
            return upper
        if upper == " ":
            return "SPACE"
    name = getattr(key, "name", "")
    if not name:
        return None
    upper = str(name).strip().upper()
    alias = {
        "PAGE_UP": "PAGEUP",
        "PAGE_DOWN": "PAGEDOWN",
        "CAPS_LOCK": "CAPSLOCK",
        "RETURN": "ENTER",
    }
    return alias.get(upper, upper)


class ActionRecorder:
    """Captura interações do usuário em MacroStep estruturados."""

    def __init__(
        self,
        record_delays: bool = True,
        ignored_keys: set[str] | None = None,
        on_step_recorded: Callable[[MacroStep], None] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.record_delays = record_delays
        self.ignored_keys = {k.upper() for k in (ignored_keys or {"F6", "F8", "ESC", "ESCAPE"})}
        self._on_step_recorded = on_step_recorded
        self._clock = clock or time.monotonic

        self._lock = threading.Lock()
        self._recording = False
        self._steps: list[MacroStep] = []
        self._last_action_ts: float | None = None
        self._press_state: tuple[int, int, MouseButton, float] | None = None
        self._pending_scroll: dict[str, object] | None = None

        self._mouse_listener: mouse.Listener | None = None
        self._key_listener: keyboard.Listener | None = None

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._recording

    def start(self) -> None:
        """Inicia os listeners globais de mouse e teclado."""
        with self._lock:
            if self._recording:
                return
            self._recording = True
            self._steps = []
            self._last_action_ts = self._clock()
            self._press_state = None
            self._pending_scroll = None

            self._mouse_listener = mouse.Listener(
                on_click=self._on_mouse_click,
                on_scroll=self._on_mouse_scroll,
            )
            self._key_listener = keyboard.Listener(on_press=self._on_key_press)
            self._mouse_listener.start()
            self._key_listener.start()

    def stop(self) -> list[MacroStep]:
        """Para a gravação e retorna a lista de passos capturados."""
        with self._lock:
            if not self._recording:
                return list(self._steps)
            self._recording = False
            self._flush_pending_scroll_locked()
            m_listener = self._mouse_listener
            k_listener = self._key_listener
            self._mouse_listener = None
            self._key_listener = None
            result = list(self._steps)

        if m_listener is not None:
            m_listener.stop()
        if k_listener is not None:
            k_listener.stop()
        return result

    def _emit_step_locked(self, step: MacroStep) -> None:
        self._steps.append(step)
        if self._on_step_recorded is not None:
            try:
                self._on_step_recorded(step)
            except Exception:
                pass

    def _maybe_add_wait_locked(self, now: float) -> None:
        if not self.record_delays or self._last_action_ts is None:
            self._last_action_ts = now
            return
        delta_ms = int(round((now - self._last_action_ts) * 1000))
        self._last_action_ts = now
        if delta_ms >= 150:
            clamped = min(10_000, delta_ms)
            self._emit_step_locked(
                MacroStep(step_type=StepType.WAIT, duration_ms=clamped, delay_after_ms=0)
            )

    def _flush_pending_scroll_locked(self) -> None:
        if self._pending_scroll is None:
            return
        direction = self._pending_scroll["direction"]
        clicks = int(self._pending_scroll["clicks"])
        sx = int(self._pending_scroll["x"])
        sy = int(self._pending_scroll["y"])
        self._pending_scroll = None
        self._emit_step_locked(
            MacroStep(
                step_type=StepType.SCROLL,
                x=sx,
                y=sy,
                use_position=True,
                scroll_direction=direction,  # type: ignore[arg-type]
                scroll_clicks=max(1, clicks),
                delay_after_ms=150,
            )
        )

    def flush_pending_scroll(self) -> None:
        with self._lock:
            self._flush_pending_scroll_locked()

    def _process_mouse_press(self, x: int, y: int, button: MouseButton) -> None:
        with self._lock:
            if not self._recording:
                return
            self._flush_pending_scroll_locked()
            self._press_state = (int(x), int(y), button, self._clock())

    def _process_mouse_release(self, x: int, y: int, button: MouseButton) -> None:
        with self._lock:
            if not self._recording:
                return
            press = self._press_state
            self._press_state = None
            now = self._clock()
            if press is None:
                self._maybe_add_wait_locked(now)
                self._emit_step_locked(
                    MacroStep(step_type=StepType.CLICK, x=int(x), y=int(y), button=button, delay_after_ms=150)
                )
                return

            px, py, pbtn, pts = press
            self._maybe_add_wait_locked(pts)
            dist = math.hypot(int(x) - px, int(y) - py)
            if dist >= 15.0:
                dur = max(120, min(5000, int(round((now - pts) * 1000))))
                self._emit_step_locked(
                    MacroStep(
                        step_type=StepType.DRAG,
                        x=px,
                        y=py,
                        x2=int(x),
                        y2=int(y),
                        button=pbtn,
                        duration_ms=dur,
                        delay_after_ms=150,
                    )
                )
            else:
                self._emit_step_locked(
                    MacroStep(step_type=StepType.CLICK, x=px, y=py, button=pbtn, delay_after_ms=150)
                )
            self._last_action_ts = now

    def _process_mouse_scroll(self, x: int, y: int, dy: int) -> None:
        if dy == 0:
            return
        direction = ScrollDirection.UP if dy > 0 else ScrollDirection.DOWN
        amount = max(1, abs(int(dy)))
        with self._lock:
            if not self._recording:
                return
            now = self._clock()
            pending = self._pending_scroll
            if (
                pending is not None
                and pending["direction"] == direction
                and (now - float(pending["ts"])) <= 0.25
            ):
                pending["clicks"] = int(pending["clicks"]) + amount
                pending["ts"] = now
                self._last_action_ts = now
                return

            self._flush_pending_scroll_locked()
            self._maybe_add_wait_locked(now)
            self._pending_scroll = {
                "direction": direction,
                "clicks": amount,
                "x": int(x),
                "y": int(y),
                "ts": now,
            }

    def _process_key_press(self, key_name: str | None) -> None:
        if not key_name:
            return
        clean = key_name.strip().upper()
        if clean in self.ignored_keys or clean in {
            "CTRL_L",
            "CTRL_R",
            "ALT_L",
            "ALT_R",
            "ALT_GR",
            "SHIFT",
            "SHIFT_R",
            "CMD",
            "CMD_R",
        }:
            return
        with self._lock:
            if not self._recording:
                return
            self._flush_pending_scroll_locked()
            now = self._clock()
            self._maybe_add_wait_locked(now)
            self._emit_step_locked(
                MacroStep(step_type=StepType.KEY, key_name=clean, delay_after_ms=150)
            )

    def _on_mouse_click(self, x: int, y: int, button: mouse.Button, pressed: bool) -> None:
        btn_enum = _pynput_button_to_enum(button)
        if pressed:
            self._process_mouse_press(x, y, btn_enum)
        else:
            self._process_mouse_release(x, y, btn_enum)

    def _on_mouse_scroll(self, x: int, y: int, _dx: int, dy: int) -> None:
        self._process_mouse_scroll(x, y, dy)

    def _on_key_press(self, key: object) -> None:
        self._process_key_press(_pynput_key_to_name(key))
