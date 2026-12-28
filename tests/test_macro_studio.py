"""Testes unitários do Macro Studio (sem mover/clicar o mouse real)."""

from __future__ import annotations

import ctypes
import random
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from macro_studio.engine import MacroEngine
from macro_studio.models import (
    ClickMode,
    ClickType,
    MacroStep,
    MacroWorkflow,
    MatchAction,
    MouseButton,
    ScrollDirection,
    StepType,
    create_shop_refresh_example,
    format_loop_stats,
    get_app_dir,
    load_workflow,
    save_workflow,
)
from macro_studio.recorder import ActionRecorder
from macro_studio.vision import MatchResult, load_template_bgr, match_template_in_image
from macro_studio.win32_io import (
    INPUT,
    MonitorInfo,
    make_lparam,
    make_wheel_wparam,
    wheel_delta_to_dword,
)


class FakeIOBackend:
    """Backend simulado para testar execução da engine sem hardware real."""

    def __init__(self, cursor_pos: tuple[int, int] = (500, 500)) -> None:
        self.cursor_pos = cursor_pos
        self.monitors = [
            MonitorInfo(device="\\\\.\\DISPLAY1", index=1, is_primary=True, left=0, top=0, right=2560, bottom=1440),
            MonitorInfo(device="\\\\.\\DISPLAY2", index=2, is_primary=False, left=-1920, top=248, right=0, bottom=1328),
        ]
        self.events: list[tuple] = []
        self.bg_events: list[tuple] = []
        self.valid_hwnds: set[int] = {77777}
        self.pressed_vks: set[int] = set()
        self.pressed_hotkeys: set[str] = set()
        self._lock = threading.Lock()

    def get_cursor_pos(self) -> tuple[int, int]:
        with self._lock:
            return self.cursor_pos

    def list_monitors(self) -> list[MonitorInfo]:
        return list(self.monitors)

    def send_click(
        self,
        x: int,
        y: int,
        button: MouseButton = MouseButton.LEFT,
        click_type: ClickType = ClickType.SINGLE,
    ) -> None:
        with self._lock:
            self.events.append(("click", x, y, button, click_type))

    def send_scroll(
        self,
        direction: ScrollDirection,
        clicks: int = 5,
        x: int | None = None,
        y: int | None = None,
    ) -> None:
        with self._lock:
            self.events.append(("scroll", direction, clicks, x, y))

    def send_drag(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
        button: MouseButton = MouseButton.LEFT,
    ) -> None:
        with self._lock:
            self.events.append(("drag", x1, y1, x2, y2, duration_ms, button))

    def send_key(self, key_name: str) -> None:
        with self._lock:
            self.events.append(("key", key_name))

    def is_window_valid(self, hwnd: int) -> bool:
        with self._lock:
            return hwnd in self.valid_hwnds

    def send_background_click(
        self,
        hwnd: int,
        screen_x: int,
        screen_y: int,
        button: MouseButton = MouseButton.LEFT,
        click_type: ClickType = ClickType.SINGLE,
    ) -> bool:
        with self._lock:
            if hwnd not in self.valid_hwnds:
                return False
            self.bg_events.append(("bg_click", hwnd, screen_x, screen_y, button, click_type))
            return True

    def send_background_scroll(
        self,
        hwnd: int,
        direction: ScrollDirection,
        clicks: int = 5,
        screen_x: int | None = None,
        screen_y: int | None = None,
    ) -> bool:
        with self._lock:
            if hwnd not in self.valid_hwnds:
                return False
            self.bg_events.append(("bg_scroll", hwnd, direction, clicks, screen_x, screen_y))
            return True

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
        with self._lock:
            if hwnd not in self.valid_hwnds:
                return False
            self.bg_events.append(("bg_drag", hwnd, x1, y1, x2, y2, duration_ms, button))
            return True

    def send_background_key(self, hwnd: int, key_name: str) -> bool:
        with self._lock:
            if hwnd not in self.valid_hwnds:
                return False
            self.bg_events.append(("bg_key", hwnd, key_name))
            return True

    def is_vk_pressed(self, vk: int) -> bool:
        return vk in self.pressed_vks

    def is_hotkey_pressed(self, hotkey_str: str) -> bool:
        return hotkey_str.upper() in self.pressed_hotkeys


class FakeVisionBackend:
    """Backend simulado de busca de templates por nome de arquivo."""

    def __init__(self, responses: dict[str, list[MatchResult] | MatchResult] | None = None) -> None:
        self.responses = responses or {}
        self.calls: list[tuple[str, float, str | None]] = []

    def find_template(
        self,
        template_path: Path,
        confidence: float = 0.85,
        monitor: MonitorInfo | None = None,
    ) -> MatchResult:
        name = template_path.name
        self.calls.append((name, confidence, monitor.device if monitor else None))
        entry = self.responses.get(name)
        if isinstance(entry, list):
            if entry:
                return entry.pop(0)
            return MatchResult(found=False, confidence=0.1)
        if isinstance(entry, MatchResult):
            return entry
        return MatchResult(found=False, confidence=0.1)


class TestModels(unittest.TestCase):
    def test_workflow_roundtrip_all_step_types(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "fluxo.json"
            wf = MacroWorkflow(
                name="Teste Geral",
                repeat_count=3,
                jitter_ms=25,
                monitor_device="\\\\.\\DISPLAY2",
                step_by_step=True,
                dry_run=True,
                step_hotkey="F9",
                steps=[
                    MacroStep(step_type=StepType.CLICK, x=100, y=200, button=MouseButton.RIGHT, click_type=ClickType.DOUBLE),
                    MacroStep(
                        step_type=StepType.SCROLL,
                        x=300,
                        y=400,
                        use_position=True,
                        scroll_direction=ScrollDirection.DOWN,
                        scroll_clicks=7,
                    ),
                    MacroStep(step_type=StepType.DRAG, x=10, y=20, x2=110, y2=220, duration_ms=400),
                    MacroStep(step_type=StepType.KEY, key_name="ENTER"),
                    MacroStep(step_type=StepType.WAIT, duration_ms=650),
                    MacroStep(
                        step_type=StepType.IMAGE,
                        template_path="covenant.png",
                        confidence=0.88,
                        timeout_ms=1200,
                        offset_x=500,
                        offset_y=-10,
                        if_found_action=MatchAction.CONTINUE,
                        if_not_found_action=MatchAction.SKIP_NEXT,
                        if_not_found_skip=2,
                    ),
                ],
            )
            save_workflow(wf, path)
            loaded = load_workflow(path)
            self.assertEqual(loaded, wf.normalized())

    def test_shop_refresh_example_contains_scroll_and_images(self) -> None:
        example = create_shop_refresh_example()
        types = {step.step_type for step in example.steps}
        self.assertIn(StepType.IMAGE, types)
        self.assertIn(StepType.SCROLL, types)
        self.assertIn(StepType.WAIT, types)

    def test_get_app_dir_frozen_and_source(self) -> None:
        self.assertTrue((get_app_dir() / "macro_studio").is_dir())
        with mock.patch("macro_studio.models.sys.frozen", True, create=True), mock.patch(
            "macro_studio.models.sys.executable", r"C:\Apps\MacroStudio.exe"
        ):
            self.assertEqual(get_app_dir(), Path(r"C:\Apps"))

    def test_format_loop_stats_finite_and_infinite(self) -> None:
        self.assertEqual(format_loop_stats(0, 10, 0), "Loops: 0/10 (faltam 10) • Imagens: 0")
        self.assertEqual(format_loop_stats(4, 10, 3), "Loops: 4/10 (faltam 6) • Imagens: 3")
        self.assertEqual(format_loop_stats(10, 10, 5), "Loops: 10/10 (faltam 0) • Imagens: 5")
        self.assertEqual(format_loop_stats(12, 10, 5), "Loops: 12/10 (faltam 0) • Imagens: 5")
        self.assertEqual(format_loop_stats(3, 0, 2), "Loops: 3 (∞) • Imagens: 2")

    def test_workflow_roundtrip_resets_target_hwnd_on_load(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "bg.json"
            wf = MacroWorkflow(
                name="Segundo Plano",
                click_mode=ClickMode.BACKGROUND,
                target_hwnd=77777,
                target_window_title="Epic Seven",
            )
            save_workflow(wf, path)
            loaded = load_workflow(path)
            self.assertEqual(loaded.click_mode, ClickMode.BACKGROUND)
            self.assertEqual(loaded.target_window_title, "Epic Seven")
            self.assertEqual(loaded.target_hwnd, 0)


class TestWin32IO(unittest.TestCase):
    def test_input_struct_size_and_wheel_delta_conversion(self) -> None:
        expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
        self.assertEqual(ctypes.sizeof(INPUT), expected)
        self.assertEqual(wheel_delta_to_dword(120), 120)
        self.assertEqual(wheel_delta_to_dword(-120), 0xFFFFFF88)

    def test_make_lparam_and_wheel_wparam(self) -> None:
        self.assertEqual(make_lparam(100, 200), (200 << 16) | 100)
        self.assertEqual(make_lparam(-50, 200), (200 << 16) | ((-50) & 0xFFFF))
        self.assertEqual(make_wheel_wparam(-120), 0xFF880000)
        self.assertEqual(make_wheel_wparam(120), 0x00780000)

    def test_monitor_contains_negative_coordinates(self) -> None:
        mon = MonitorInfo(device="\\\\.\\DISPLAY2", index=2, is_primary=False, left=-1920, top=248, right=0, bottom=1328)
        self.assertTrue(mon.contains(-500, 600))
        self.assertFalse(mon.contains(100, 600))


class TestVision(unittest.TestCase):
    def test_match_template_with_negative_monitor_origin_and_unicode_path(self) -> None:
        screen = np.zeros((120, 160, 3), dtype=np.uint8)
        template = np.zeros((20, 30, 3), dtype=np.uint8)
        template[:, :] = (40, 200, 90)
        template[5:15, 10:20] = (255, 255, 255)
        screen[40:60, 70:100] = template

        found = match_template_in_image(screen, template, confidence=0.95, origin_x=-1920, origin_y=200)
        self.assertTrue(found.found)
        self.assertEqual(found.top_left_x, -1920 + 70)
        self.assertEqual(found.top_left_y, 200 + 40)
        self.assertEqual(found.center_x, -1920 + 70 + 15)
        self.assertEqual(found.center_y, 200 + 40 + 10)

        missing_tpl = np.zeros((20, 30, 3), dtype=np.uint8)
        missing_tpl[:, :15] = (220, 20, 20)
        missing_tpl[:, 15:] = (20, 20, 220)
        missing = match_template_in_image(screen, missing_tpl, confidence=0.80)
        self.assertFalse(missing.found)

        huge_tpl = np.zeros((200, 200, 3), dtype=np.uint8)
        oversize = match_template_in_image(screen, huge_tpl, confidence=0.80)
        self.assertFalse(oversize.found)

        with tempfile.TemporaryDirectory() as tmpdir:
            unicode_path = Path(tmpdir) / "ícone_teste_ação.png"
            ok, encoded = cv2.imencode(".png", template)
            self.assertTrue(ok)
            encoded.tofile(str(unicode_path))
            loaded = load_template_bgr(unicode_path)
            self.assertEqual(loaded.shape, template.shape)


class TestActionRecorder(unittest.TestCase):
    def test_groups_scrolls_and_distinguishes_click_vs_drag(self) -> None:
        now = [10.0]
        rec = ActionRecorder(record_delays=True, clock=lambda: now[0])
        rec.start()
        try:
            now[0] = 10.5
            rec._process_mouse_press(100, 200, MouseButton.LEFT)
            now[0] = 10.55
            rec._process_mouse_release(103, 202, MouseButton.LEFT)

            now[0] = 10.65
            rec._process_mouse_scroll(500, 500, -1)
            now[0] = 10.70
            rec._process_mouse_scroll(500, 500, -2)

            now[0] = 11.10
            rec._process_mouse_press(400, 400, MouseButton.LEFT)
            now[0] = 11.40
            rec._process_mouse_release(400, 200, MouseButton.LEFT)

            now[0] = 11.50
            rec._process_key_press("F8")
            rec._process_key_press("ENTER")
        finally:
            steps = rec.stop()

        types = [s.step_type for s in steps]
        self.assertEqual(types, [StepType.WAIT, StepType.CLICK, StepType.SCROLL, StepType.WAIT, StepType.DRAG, StepType.KEY])
        scroll_step = steps[2]
        self.assertEqual(scroll_step.scroll_direction, ScrollDirection.DOWN)
        self.assertEqual(scroll_step.scroll_clicks, 3)
        self.assertEqual(steps[4].y2, 200)
        self.assertEqual(steps[5].key_name, "ENTER")


class TestMacroEngine(unittest.TestCase):
    def test_shop_refresh_flow_with_skip_scroll_and_stop(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tpl_dir = Path(tmpdir)
            for name in ("covenant.png", "confirmar.png", "mystic.png", "refresh.png", "sem_skystone.png"):
                (tpl_dir / name).write_bytes(b"png")

            io = FakeIOBackend(cursor_pos=(500, 500))
            vision = FakeVisionBackend(
                responses={
                    "covenant.png": [MatchResult(found=True, confidence=0.95, center_x=300, center_y=250)],
                    "confirmar.png": [MatchResult(found=True, confidence=0.93, center_x=900, center_y=700)],
                    "mystic.png": [MatchResult(found=False, confidence=0.40)],
                    "refresh.png": [MatchResult(found=True, confidence=0.92, center_x=200, center_y=900)],
                    "sem_skystone.png": [
                        MatchResult(found=False, confidence=0.20),
                        MatchResult(found=True, confidence=0.97, center_x=640, center_y=400),
                    ],
                }
            )

            wf = MacroWorkflow(
                name="Teste Shop",
                repeat_count=0,
                jitter_ms=0,
                steps=[
                    MacroStep(
                        step_type=StepType.IMAGE,
                        template_path="covenant.png",
                        offset_x=500,
                        if_not_found_action=MatchAction.SKIP_NEXT,
                        if_not_found_skip=1,
                        delay_after_ms=0,
                    ),
                    MacroStep(step_type=StepType.IMAGE, template_path="confirmar.png", delay_after_ms=0),
                    MacroStep(
                        step_type=StepType.IMAGE,
                        template_path="mystic.png",
                        offset_x=500,
                        if_not_found_action=MatchAction.SKIP_NEXT,
                        if_not_found_skip=1,
                        delay_after_ms=0,
                    ),
                    MacroStep(step_type=StepType.IMAGE, template_path="confirmar.png", delay_after_ms=0),
                    MacroStep(
                        step_type=StepType.SCROLL,
                        x=600,
                        y=500,
                        use_position=True,
                        scroll_direction=ScrollDirection.DOWN,
                        scroll_clicks=6,
                        delay_after_ms=0,
                    ),
                    MacroStep(
                        step_type=StepType.IMAGE,
                        template_path="sem_skystone.png",
                        click_on_match=False,
                        if_found_action=MatchAction.STOP,
                        delay_after_ms=0,
                    ),
                    MacroStep(step_type=StepType.IMAGE, template_path="refresh.png", delay_after_ms=0),
                ],
            )

            done = threading.Event()
            engine = MacroEngine(
                workflow=wf,
                templates_dir=tpl_dir,
                io_backend=io,
                vision_backend=vision,
                on_state_change=lambda r: done.set() if not r else None,
            )
            engine.start()
            self.assertTrue(done.wait(timeout=3.0))
            self.assertEqual(engine.loop_count, 1)
            self.assertEqual(engine.image_hits.get("covenant.png"), 1)
            self.assertEqual(engine.image_hits.get("confirmar.png"), 1)
            self.assertEqual(engine.image_hits.get("refresh.png"), 1)
            self.assertEqual(engine.image_hits.get("sem_skystone.png"), 1)

            self.assertEqual(
                io.events[:3],
                [
                    ("click", 800, 250, MouseButton.LEFT, ClickType.SINGLE),
                    ("click", 900, 700, MouseButton.LEFT, ClickType.SINGLE),
                    ("scroll", ScrollDirection.DOWN, 6, 600, 500),
                ],
            )

    def test_pauses_when_cursor_leaves_selected_monitor_and_stops_fast(self) -> None:
        io = FakeIOBackend(cursor_pos=(-300, 500))
        paused_seen = threading.Event()
        resumed_seen = threading.Event()
        clicked = threading.Event()

        def on_pause(paused: bool) -> None:
            if paused:
                paused_seen.set()
            elif paused_seen.is_set():
                resumed_seen.set()

        wf = MacroWorkflow(
            monitor_device="\\\\.\\DISPLAY1",
            pause_outside_monitor=True,
            jitter_ms=0,
            steps=[
                MacroStep(step_type=StepType.CLICK, x=100, y=100, delay_after_ms=0),
                MacroStep(step_type=StepType.WAIT, duration_ms=5000),
            ],
        )
        engine = MacroEngine(
            workflow=wf,
            io_backend=io,
            vision_backend=FakeVisionBackend(),
            on_pause_change=on_pause,
            on_step_active=lambda idx: clicked.set() if idx == 1 else None,
            rng=random.Random(1),
        )
        engine.start()
        try:
            self.assertTrue(paused_seen.wait(timeout=1.5))
            self.assertEqual(len(io.events), 0)

            with io._lock:
                io.cursor_pos = (400, 400)
            self.assertTrue(resumed_seen.wait(timeout=1.5))
            self.assertTrue(clicked.wait(timeout=1.5))
            self.assertEqual(io.events[0], ("click", 100, 100, MouseButton.LEFT, ClickType.SINGLE))

            t0 = time.monotonic()
            engine.stop()
            self.assertLess(time.monotonic() - t0, 0.4)
        finally:
            engine.shutdown()

    def test_dry_run_skips_real_inputs_and_emits_visual_hints(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tpl_dir = Path(tmpdir)
            (tpl_dir / "ok.png").write_bytes(b"png")
            (tpl_dir / "miss.png").write_bytes(b"png")

            io = FakeIOBackend()
            vision = FakeVisionBackend(
                responses={
                    "ok.png": MatchResult(found=True, confidence=0.91, center_x=200, center_y=300, width=20, height=20),
                    "miss.png": MatchResult(found=False, confidence=0.62, center_x=400, center_y=500, width=24, height=24),
                }
            )
            hints: list[dict] = []
            done = threading.Event()
            wf = MacroWorkflow(
                repeat_count=1,
                jitter_ms=0,
                dry_run=True,
                steps=[
                    MacroStep(step_type=StepType.IMAGE, template_path="ok.png", offset_x=50, delay_after_ms=0),
                    MacroStep(
                        step_type=StepType.IMAGE,
                        template_path="miss.png",
                        if_not_found_action=MatchAction.SKIP_NEXT,
                        if_not_found_skip=1,
                        delay_after_ms=0,
                    ),
                    MacroStep(step_type=StepType.CLICK, x=10, y=20, delay_after_ms=0),
                    MacroStep(step_type=StepType.SCROLL, x=30, y=40, use_position=True, scroll_clicks=3, delay_after_ms=0),
                ],
            )
            engine = MacroEngine(
                workflow=wf,
                templates_dir=tpl_dir,
                io_backend=io,
                vision_backend=vision,
                on_visual_hint=hints.append,
                on_state_change=lambda r: done.set() if not r else None,
            )
            engine.start()
            self.assertTrue(done.wait(timeout=2.0))
            self.assertEqual(io.events, [])
            self.assertEqual(len(hints), 3)
            self.assertTrue(hints[0]["found"])
            self.assertEqual(hints[0]["click_x"], 250)
            self.assertFalse(hints[1]["found"])
            self.assertEqual(hints[2]["kind"], "point")

    def test_step_by_step_waits_for_step_next_and_unblocks_on_stop(self) -> None:
        io = FakeIOBackend()
        waiting_events: list[tuple[bool, int]] = []
        waiting_step1 = threading.Event()
        waiting_step2 = threading.Event()
        stopped = threading.Event()

        def on_debug_wait(waiting: bool, next_idx: int) -> None:
            waiting_events.append((waiting, next_idx))
            if waiting and next_idx == 1:
                waiting_step1.set()
            elif waiting and next_idx == 2:
                waiting_step2.set()

        wf = MacroWorkflow(
            repeat_count=1,
            jitter_ms=0,
            step_by_step=True,
            steps=[
                MacroStep(step_type=StepType.CLICK, x=10, y=10, delay_after_ms=0),
                MacroStep(step_type=StepType.CLICK, x=20, y=20, delay_after_ms=0),
                MacroStep(step_type=StepType.CLICK, x=30, y=30, delay_after_ms=0),
            ],
        )
        engine = MacroEngine(
            workflow=wf,
            io_backend=io,
            vision_backend=FakeVisionBackend(),
            on_debug_wait=on_debug_wait,
            on_state_change=lambda r: stopped.set() if not r else None,
        )
        engine.start()
        try:
            self.assertTrue(waiting_step1.wait(timeout=1.5))
            self.assertEqual(len(io.events), 1)
            self.assertTrue(engine.is_waiting_step)

            engine.step_next()
            self.assertTrue(waiting_step2.wait(timeout=1.5))
            self.assertEqual(len(io.events), 2)

            t0 = time.monotonic()
            engine.stop()
            self.assertTrue(stopped.wait(timeout=1.0))
            self.assertLess(time.monotonic() - t0, 0.4)
            self.assertEqual(len(io.events), 2)
        finally:
            engine.shutdown()

    def test_run_single_step_executes_only_target_index(self) -> None:
        io = FakeIOBackend()
        done = threading.Event()
        wf = MacroWorkflow(
            repeat_count=0,
            jitter_ms=0,
            steps=[
                MacroStep(step_type=StepType.CLICK, x=11, y=11, delay_after_ms=0),
                MacroStep(step_type=StepType.SCROLL, x=22, y=33, use_position=True, scroll_clicks=4, delay_after_ms=0),
                MacroStep(step_type=StepType.CLICK, x=44, y=44, delay_after_ms=0),
            ],
        )
        engine = MacroEngine(
            workflow=wf,
            io_backend=io,
            vision_backend=FakeVisionBackend(),
            on_state_change=lambda r: done.set() if not r else None,
        )
        self.assertTrue(engine.run_single_step(1))
        self.assertTrue(done.wait(timeout=1.5))
        self.assertFalse(engine.is_running)
        self.assertEqual(io.events, [("scroll", ScrollDirection.DOWN, 4, 22, 33)])

    def test_finite_repeat_logs_done_and_remaining_loops(self) -> None:
        io = FakeIOBackend()
        logs: list[str] = []
        done = threading.Event()
        wf = MacroWorkflow(
            repeat_count=2,
            jitter_ms=0,
            steps=[MacroStep(step_type=StepType.CLICK, x=10, y=10, delay_after_ms=0)],
        )
        engine = MacroEngine(
            workflow=wf,
            io_backend=io,
            vision_backend=FakeVisionBackend(),
            on_log=logs.append,
            on_state_change=lambda r: done.set() if not r else None,
        )
        engine.start()
        self.assertTrue(done.wait(timeout=2.0))
        self.assertEqual(engine.loop_count, 2)
        self.assertTrue(any("Loop 1/2 concluído (faltam 1)." in msg for msg in logs))
        self.assertTrue(any("Concluído: 2/2 loop(s) executado(s) (faltam 0)." in msg for msg in logs))

    def test_background_mode_runs_click_scroll_image_without_moving_cursor_or_pausing(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tpl_dir = Path(tmpdir)
            (tpl_dir / "covenant.png").write_bytes(b"png")

            # Cursor do usuário está no Monitor 2 (-500, 500), mas macro alvo está no Monitor 1.
            io = FakeIOBackend(cursor_pos=(-500, 500))
            vision = FakeVisionBackend(
                responses={
                    "covenant.png": MatchResult(found=True, confidence=0.95, center_x=300, center_y=250, width=20, height=20)
                }
            )
            done = threading.Event()
            wf = MacroWorkflow(
                repeat_count=1,
                jitter_ms=0,
                click_mode=ClickMode.BACKGROUND,
                target_hwnd=77777,
                target_window_title="Epic Seven",
                monitor_device="\\\\.\\DISPLAY1",
                pause_outside_monitor=True,
                steps=[
                    MacroStep(step_type=StepType.IMAGE, template_path="covenant.png", offset_x=520, delay_after_ms=0),
                    MacroStep(
                        step_type=StepType.SCROLL,
                        x=600,
                        y=500,
                        use_position=True,
                        scroll_direction=ScrollDirection.DOWN,
                        scroll_clicks=6,
                        delay_after_ms=0,
                    ),
                    MacroStep(step_type=StepType.CLICK, x=150, y=180, delay_after_ms=0),
                ],
            )
            engine = MacroEngine(
                workflow=wf,
                templates_dir=tpl_dir,
                io_backend=io,
                vision_backend=vision,
                on_state_change=lambda r: done.set() if not r else None,
            )
            engine.start()
            self.assertTrue(done.wait(timeout=2.0))
            self.assertEqual(io.events, [])
            self.assertEqual(
                io.bg_events,
                [
                    ("bg_click", 77777, 820, 250, MouseButton.LEFT, ClickType.SINGLE),
                    ("bg_scroll", 77777, ScrollDirection.DOWN, 6, 600, 500),
                    ("bg_click", 77777, 150, 180, MouseButton.LEFT, ClickType.SINGLE),
                ],
            )

    def test_background_mode_stops_cleanly_when_window_invalid(self) -> None:
        io = FakeIOBackend()
        io.valid_hwnds.clear()
        logs: list[str] = []
        done = threading.Event()
        wf = MacroWorkflow(
            repeat_count=1,
            jitter_ms=0,
            click_mode=ClickMode.BACKGROUND,
            target_hwnd=77777,
            steps=[MacroStep(step_type=StepType.CLICK, x=10, y=10, delay_after_ms=0)],
        )
        engine = MacroEngine(
            workflow=wf,
            io_backend=io,
            vision_backend=FakeVisionBackend(),
            on_log=logs.append,
            on_state_change=lambda r: done.set() if not r else None,
        )
        engine.start()
        self.assertTrue(done.wait(timeout=1.5))
        self.assertFalse(engine.is_running)
        self.assertEqual(io.bg_events, [])
        self.assertTrue(any("Janela alvo fechada ou inválida" in msg for msg in logs))


if __name__ == "__main__":
    unittest.main()
