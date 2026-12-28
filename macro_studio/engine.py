"""Motor de execução de macros com visão computacional, scroll, monitores e debug."""

from __future__ import annotations

import random
import threading
import time
from pathlib import Path
from typing import Any, Callable, Protocol

from macro_studio.models import (
    ClickMode,
    ClickType,
    MacroStep,
    MacroWorkflow,
    MatchAction,
    MouseButton,
    ScrollDirection,
    StepType,
    get_app_dir,
)
from macro_studio.vision import MatchResult, OpenCVVisionBackend
from macro_studio.win32_io import (
    VK_ESCAPE,
    MonitorInfo,
    Win32IOBackend,
    get_monitor_by_device,
)


class IOBackend(Protocol):
    def get_cursor_pos(self) -> tuple[int, int]: ...
    def list_monitors(self) -> list[MonitorInfo]: ...
    def send_click(
        self,
        x: int,
        y: int,
        button: MouseButton = MouseButton.LEFT,
        click_type: ClickType = ClickType.SINGLE,
    ) -> None: ...
    def send_scroll(
        self,
        direction: ScrollDirection,
        clicks: int = 5,
        x: int | None = None,
        y: int | None = None,
    ) -> None: ...
    def send_drag(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
        button: MouseButton = MouseButton.LEFT,
    ) -> None: ...
    def send_key(self, key_name: str) -> None: ...
    def is_window_valid(self, hwnd: int) -> bool: ...
    def send_background_click(
        self,
        hwnd: int,
        screen_x: int,
        screen_y: int,
        button: MouseButton = MouseButton.LEFT,
        click_type: ClickType = ClickType.SINGLE,
    ) -> bool: ...
    def send_background_scroll(
        self,
        hwnd: int,
        direction: ScrollDirection,
        clicks: int = 5,
        screen_x: int | None = None,
        screen_y: int | None = None,
    ) -> bool: ...
    def send_background_drag(
        self,
        hwnd: int,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
        button: MouseButton = MouseButton.LEFT,
    ) -> bool: ...
    def send_background_key(self, hwnd: int, key_name: str) -> bool: ...
    def is_vk_pressed(self, vk: int) -> bool: ...
    def is_hotkey_pressed(self, hotkey_str: str) -> bool: ...


class VisionBackend(Protocol):
    def find_template(
        self,
        template_path: Path,
        confidence: float = 0.85,
        monitor: MonitorInfo | None = None,
    ) -> MatchResult: ...


class MacroEngine:
    """Executa MacroWorkflow passo a passo, com suporte a simulação e passo a passo."""

    def __init__(
        self,
        workflow: MacroWorkflow | None = None,
        templates_dir: Path | None = None,
        io_backend: IOBackend | None = None,
        vision_backend: VisionBackend | None = None,
        on_state_change: Callable[[bool], None] | None = None,
        on_pause_change: Callable[[bool], None] | None = None,
        on_step_active: Callable[[int], None] | None = None,
        on_log: Callable[[str], None] | None = None,
        on_stats: Callable[[int, dict[str, int]], None] | None = None,
        on_record_hotkey: Callable[[], None] | None = None,
        on_esc_pressed: Callable[[], None] | None = None,
        on_debug_wait: Callable[[bool, int], None] | None = None,
        on_visual_hint: Callable[[dict[str, Any]], None] | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self._workflow = (workflow or MacroWorkflow()).normalized()
        self._templates_dir = templates_dir or (get_app_dir() / "templates")
        self._io: IOBackend = io_backend or Win32IOBackend()
        self._vision: VisionBackend = vision_backend or OpenCVVisionBackend()

        self._on_state_change = on_state_change
        self._on_pause_change = on_pause_change
        self._on_step_active = on_step_active
        self._on_log = on_log
        self._on_stats = on_stats
        self._on_record_hotkey = on_record_hotkey
        self._on_esc_pressed = on_esc_pressed
        self._on_debug_wait = on_debug_wait
        self._on_visual_hint = on_visual_hint
        self._rng = rng or random.Random()

        self._lock = threading.Lock()
        self._is_running = False
        self._paused_outside_monitor = False
        self._waiting_step = False
        self._hotkeys_paused = False
        self._single_step_index: int | None = None
        self._loop_count = 0
        self._image_hits: dict[str, int] = {}

        self._stop_event = threading.Event()
        self._step_event = threading.Event()
        self._shutdown_event = threading.Event()
        self._run_thread: threading.Thread | None = None
        self._hotkey_thread: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._is_running

    @property
    def is_waiting_step(self) -> bool:
        with self._lock:
            return self._waiting_step

    @property
    def workflow(self) -> MacroWorkflow:
        with self._lock:
            return self._workflow

    @property
    def loop_count(self) -> int:
        with self._lock:
            return self._loop_count

    @property
    def image_hits(self) -> dict[str, int]:
        with self._lock:
            return dict(self._image_hits)

    def update_workflow(self, workflow: MacroWorkflow) -> None:
        norm = workflow.normalized()
        with self._lock:
            self._workflow = norm

    def set_hotkeys_paused(self, paused: bool) -> None:
        with self._lock:
            self._hotkeys_paused = bool(paused)

    def compute_wait_seconds(self, base_ms: int, jitter_ms: int) -> float:
        if base_ms <= 0:
            return 0.0
        jitter = max(0, int(jitter_ms))
        if jitter > 0:
            delta = self._rng.randint(-jitter, jitter)
            final_ms = max(10, int(base_ms) + delta)
        else:
            final_ms = max(1, int(base_ms))
        return final_ms / 1000.0

    def resolve_template_path(self, template_path: str) -> Path:
        candidate = Path(template_path)
        if candidate.is_absolute():
            return candidate
        return self._templates_dir / candidate

    def step_next(self) -> None:
        """Libera a execução do próximo passo no modo passo a passo."""
        self._step_event.set()

    def start(self) -> bool:
        return self._launch_runner(single_step_index=None)

    def run_single_step(self, step_index: int) -> bool:
        """Executa apenas o passo indicado para teste/debug rápido."""
        return self._launch_runner(single_step_index=int(step_index))

    def _launch_runner(self, single_step_index: int | None) -> bool:
        with self._lock:
            if self._is_running:
                return False
            steps = self._workflow.steps
            if not steps:
                self._notify_log("Adicione pelo menos um passo antes de executar.")
                return False
            if single_step_index is not None and not (0 <= single_step_index < len(steps)):
                self._notify_log("Selecione um passo válido para testar.")
                return False

            self._is_running = True
            self._paused_outside_monitor = False
            self._waiting_step = False
            self._single_step_index = single_step_index
            self._loop_count = 0
            self._image_hits = {}
            self._stop_event.clear()
            self._step_event.clear()
            thread = threading.Thread(target=self._run_loop, daemon=True, name="MacroStudioRunner")
            self._run_thread = thread

        self._notify_stats(0, {})
        self._notify_pause_change(False)
        self._notify_debug_wait(False, -1)
        self._notify_state_change(True)
        thread.start()
        return True

    def stop(self) -> bool:
        with self._lock:
            if not self._is_running:
                return False
            self._is_running = False
            self._paused_outside_monitor = False
            self._waiting_step = False
            self._stop_event.set()
            self._step_event.set()
            thread = self._run_thread

        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.5)

        self._notify_step_active(-1)
        self._notify_debug_wait(False, -1)
        self._notify_pause_change(False)
        self._notify_state_change(False)
        return True

    def toggle(self) -> bool:
        if self.is_running:
            self.stop()
            return False
        return self.start()

    def start_hotkey_listener(self) -> None:
        with self._lock:
            if self._hotkey_thread is not None and self._hotkey_thread.is_alive():
                return
            self._shutdown_event.clear()
            self._hotkey_thread = threading.Thread(
                target=self._hotkey_loop,
                daemon=True,
                name="MacroStudioHotkeys",
            )
            thread = self._hotkey_thread
        thread.start()

    def shutdown(self) -> None:
        self._shutdown_event.set()
        self.stop()
        with self._lock:
            hotkey_thread = self._hotkey_thread
            self._hotkey_thread = None
        if hotkey_thread is not None and hotkey_thread is not threading.current_thread():
            hotkey_thread.join(timeout=1.0)

    def _notify_state_change(self, running: bool) -> None:
        if self._on_state_change is not None:
            try:
                self._on_state_change(running)
            except Exception:
                pass

    def _notify_pause_change(self, paused: bool) -> None:
        if self._on_pause_change is not None:
            try:
                self._on_pause_change(paused)
            except Exception:
                pass

    def _notify_step_active(self, index: int) -> None:
        if self._on_step_active is not None:
            try:
                self._on_step_active(index)
            except Exception:
                pass

    def _notify_log(self, message: str) -> None:
        if self._on_log is not None:
            try:
                self._on_log(message)
            except Exception:
                pass

    def _notify_stats(self, loops: int, hits: dict[str, int]) -> None:
        if self._on_stats is not None:
            try:
                self._on_stats(loops, dict(hits))
            except Exception:
                pass

    def _notify_debug_wait(self, waiting: bool, next_idx: int) -> None:
        if self._on_debug_wait is not None:
            try:
                self._on_debug_wait(waiting, next_idx)
            except Exception:
                pass

    def _notify_visual_hint(self, payload: dict[str, Any]) -> None:
        if self._on_visual_hint is not None:
            try:
                self._on_visual_hint(payload)
            except Exception:
                pass

    def _set_paused_outside_monitor(self, paused: bool) -> None:
        with self._lock:
            if self._paused_outside_monitor == paused:
                return
            self._paused_outside_monitor = paused
        self._notify_pause_change(paused)

    def _set_waiting_step(self, waiting: bool, next_idx: int) -> None:
        with self._lock:
            self._waiting_step = waiting
        self._notify_debug_wait(waiting, next_idx)

    def _finish_from_worker(self) -> None:
        with self._lock:
            was_running = self._is_running
            was_paused = self._paused_outside_monitor
            was_waiting = self._waiting_step
            self._is_running = False
            self._paused_outside_monitor = False
            self._waiting_step = False
            self._single_step_index = None
            self._stop_event.set()
            self._step_event.set()
        self._notify_step_active(-1)
        if was_waiting:
            self._notify_debug_wait(False, -1)
        if was_paused:
            self._notify_pause_change(False)
        if was_running:
            self._notify_state_change(False)

    def _wait_if_outside_monitor(self, wf: MacroWorkflow) -> bool:
        if wf.dry_run or wf.click_mode == ClickMode.BACKGROUND or not wf.monitor_device or not wf.pause_outside_monitor:
            self._set_paused_outside_monitor(False)
            return True

        while not self._stop_event.is_set() and not self._shutdown_event.is_set():
            monitor = get_monitor_by_device(wf.monitor_device, self._io.list_monitors())
            if monitor is None:
                self._set_paused_outside_monitor(False)
                return True
            cx, cy = self._io.get_cursor_pos()
            if monitor.contains(cx, cy):
                self._set_paused_outside_monitor(False)
                return True
            self._set_paused_outside_monitor(True)
            if self._stop_event.wait(0.06):
                return False
        return False

    def _sleep_with_stop(self, seconds: float) -> bool:
        if seconds <= 0:
            return not self._stop_event.is_set()
        return not self._stop_event.wait(seconds)

    def _ensure_background_hwnd(self, wf: MacroWorkflow) -> int | None:
        if wf.target_hwnd <= 0:
            self._notify_log("Modo segundo plano: clique em 'Capturar Janela' antes de executar.")
            return None
        if not self._io.is_window_valid(wf.target_hwnd):
            self._notify_log("Janela alvo fechada ou inválida. Capture a janela novamente.")
            return None
        return wf.target_hwnd

    def _wait_for_next_debug_step(self, next_idx: int, step_hotkey: str) -> bool:
        self._step_event.clear()
        self._set_waiting_step(True, next_idx)
        self._notify_log(f"⏸ Aguardando {step_hotkey} para executar passo #{next_idx + 1}...")
        try:
            while not self._stop_event.is_set() and not self._shutdown_event.is_set():
                if self._step_event.wait(0.04):
                    return not self._stop_event.is_set() and not self._shutdown_event.is_set()
            return False
        finally:
            self._set_waiting_step(False, -1)

    def _execute_image_step(
        self,
        step_idx: int,
        step: MacroStep,
        wf: MacroWorkflow,
        target_monitor: MonitorInfo | None,
        emit_hints: bool,
    ) -> tuple[bool, int]:
        step_tag = f"#{step_idx + 1}"
        if not step.template_path:
            self._notify_log(f"[{step_tag}] Passo de imagem sem arquivo selecionado — parando.")
            return (False, 1)

        tpl_path = self.resolve_template_path(step.template_path)
        if not tpl_path.exists():
            self._notify_log(f"[{step_tag}] Imagem não encontrada em disco: {tpl_path.name}")
            return (False, 1)

        deadline = time.monotonic() + (step.timeout_ms / 1000.0)
        match = MatchResult(found=False, confidence=0.0)

        while not self._stop_event.is_set() and not self._shutdown_event.is_set():
            try:
                match = self._vision.find_template(
                    tpl_path,
                    confidence=step.confidence,
                    monitor=target_monitor,
                )
            except Exception as exc:
                self._notify_log(f"[{step_tag}] Erro ao buscar '{tpl_path.name}': {exc}")
                return (False, 1)

            if match.found or step.timeout_ms <= 0 or time.monotonic() >= deadline:
                break
            if self._stop_event.wait(0.1):
                return (False, 1)

        pct = match.confidence * 100.0
        min_pct = int(round(step.confidence * 100))

        if match.found:
            key = tpl_path.name
            with self._lock:
                self._image_hits[key] = self._image_hits.get(key, 0) + 1
                hits_snapshot = dict(self._image_hits)
                loops_snapshot = self._loop_count
            self._notify_stats(loops_snapshot, hits_snapshot)

            click_x = match.center_x + step.offset_x
            click_y = match.center_y + step.offset_y
            prefix = "[SIMULAÇÃO] " if wf.dry_run else ""
            if step.click_on_match:
                self._notify_log(
                    f"[{step_tag}] {prefix}✓ '{key}' ({pct:.1f}% ≥ {min_pct}%) → clique em ({click_x}, {click_y})"
                )
            else:
                self._notify_log(f"[{step_tag}] {prefix}✓ '{key}' ({pct:.1f}% ≥ {min_pct}%) detectado")

            if emit_hints and match.width > 0:
                self._notify_visual_hint(
                    {
                        "kind": "match",
                        "match": match,
                        "click_x": click_x,
                        "click_y": click_y,
                        "found": True,
                        "label": f"{key} ({pct:.0f}%)",
                    }
                )

            if step.click_on_match and not wf.dry_run:
                if wf.click_mode == ClickMode.BACKGROUND:
                    hwnd = self._ensure_background_hwnd(wf)
                    if hwnd is None or not self._io.send_background_click(
                        hwnd, click_x, click_y, button=step.button, click_type=step.click_type
                    ):
                        self._notify_log(f"[{step_tag}] Falha ao enviar clique em segundo plano.")
                        return (False, 1)
                else:
                    if not self._wait_if_outside_monitor(wf):
                        return (False, 1)
                    self._io.send_click(click_x, click_y, button=step.button, click_type=step.click_type)

            if step.if_found_action == MatchAction.STOP:
                self._notify_log(f"[{step_tag}] → Regra (se achar): encerrando macro.")
                return (False, 1)
            if step.if_found_action == MatchAction.SKIP_NEXT:
                self._notify_log(f"[{step_tag}] → Regra (se achar): pulando próximo(s) {step.if_found_skip} passo(s).")
                return (True, 1 + max(1, step.if_found_skip))
            return (True, 1)

        self._notify_log(
            f"[{step_tag}] • '{tpl_path.name}' não encontrada (melhor: {pct:.1f}% < {min_pct}% em ({match.center_x}, {match.center_y}))"
        )
        if emit_hints and match.width > 0:
            self._notify_visual_hint(
                {
                    "kind": "match",
                    "match": match,
                    "click_x": match.center_x,
                    "click_y": match.center_y,
                    "found": False,
                    "label": f"Melhor: {pct:.0f}% (< {min_pct}%)",
                }
            )

        if step.if_not_found_action == MatchAction.STOP:
            self._notify_log(f"[{step_tag}] → Regra (se faltar): encerrando macro.")
            return (False, 1)
        if step.if_not_found_action == MatchAction.SKIP_NEXT:
            self._notify_log(f"[{step_tag}] → Regra (se faltar): pulando próximo(s) {step.if_not_found_skip} passo(s).")
            return (True, 1 + max(1, step.if_not_found_skip))
        return (True, 1)

    def _run_loop(self) -> None:
        with self._lock:
            single_idx = self._single_step_index

        initial_wf = self.workflow
        if single_idx is not None:
            mode_txt = " (simulação)" if initial_wf.dry_run else ""
            self._notify_log(f"Debug: testando passo #{single_idx + 1}{mode_txt}.")
        elif initial_wf.dry_run:
            self._notify_log("Simulação (Dry Run) iniciada — nenhum clique real será enviado.")
        elif initial_wf.step_by_step:
            self._notify_log(f"Modo Passo a Passo iniciado (use {initial_wf.step_hotkey} para avançar).")
        elif initial_wf.click_mode == ClickMode.BACKGROUND:
            win_title = initial_wf.target_window_title or "(não capturada)"
            self._notify_log(f"Macro iniciada em segundo plano na janela '{win_title}'.")
        else:
            self._notify_log("Macro iniciada.")

        while not self._stop_event.is_set() and not self._shutdown_event.is_set():
            wf = self.workflow
            steps = wf.steps
            if not steps:
                break

            target_monitor = (
                get_monitor_by_device(wf.monitor_device, self._io.list_monitors())
                if wf.monitor_device
                else None
            )
            emit_hints = bool(wf.dry_run or wf.step_by_step or single_idx is not None)
            sim_tag = "[SIMULAÇÃO] " if wf.dry_run else ""

            idx = single_idx if single_idx is not None else 0
            aborted = False

            while idx < len(steps) and not self._stop_event.is_set() and not self._shutdown_event.is_set():
                step = steps[idx]
                step_tag = f"#{idx + 1}"
                self._notify_step_active(idx)
                advance = 1

                if step.step_type == StepType.WAIT:
                    wait_s = self.compute_wait_seconds(step.duration_ms, wf.jitter_ms)
                    if wf.dry_run:
                        wait_s = min(0.15, wait_s)
                    self._notify_log(f"[{step_tag}] {sim_tag}Esperar {step.duration_ms} ms")
                    if not self._sleep_with_stop(wait_s):
                        aborted = True
                        break
                elif step.step_type == StepType.CLICK:
                    self._notify_log(f"[{step_tag}] {sim_tag}Clique {step.button.value} em ({step.x}, {step.y})")
                    if emit_hints:
                        self._notify_visual_hint({"kind": "point", "x": step.x, "y": step.y, "label": f"Clique {step_tag}"})
                    if not wf.dry_run:
                        if wf.click_mode == ClickMode.BACKGROUND:
                            hwnd = self._ensure_background_hwnd(wf)
                            if hwnd is None or not self._io.send_background_click(
                                hwnd, step.x, step.y, button=step.button, click_type=step.click_type
                            ):
                                aborted = True
                                break
                        else:
                            if not self._wait_if_outside_monitor(wf):
                                aborted = True
                                break
                            self._io.send_click(step.x, step.y, button=step.button, click_type=step.click_type)
                elif step.step_type == StepType.SCROLL:
                    pos_desc = f" em ({step.x}, {step.y})" if step.use_position else ""
                    self._notify_log(
                        f"[{step_tag}] {sim_tag}Scroll {step.scroll_direction.value} x{step.scroll_clicks}{pos_desc}"
                    )
                    if emit_hints and step.use_position:
                        self._notify_visual_hint({"kind": "point", "x": step.x, "y": step.y, "label": f"Scroll {step_tag}"})
                    if not wf.dry_run:
                        sx = step.x if step.use_position else None
                        sy = step.y if step.use_position else None
                        if wf.click_mode == ClickMode.BACKGROUND:
                            hwnd = self._ensure_background_hwnd(wf)
                            if hwnd is None or not self._io.send_background_scroll(
                                hwnd, step.scroll_direction, clicks=step.scroll_clicks, screen_x=sx, screen_y=sy
                            ):
                                aborted = True
                                break
                        else:
                            if not self._wait_if_outside_monitor(wf):
                                aborted = True
                                break
                            self._io.send_scroll(step.scroll_direction, clicks=step.scroll_clicks, x=sx, y=sy)
                elif step.step_type == StepType.DRAG:
                    self._notify_log(f"[{step_tag}] {sim_tag}Arrastar ({step.x},{step.y}) → ({step.x2},{step.y2})")
                    if emit_hints:
                        self._notify_visual_hint({"kind": "point", "x": step.x2, "y": step.y2, "label": f"Arrasto {step_tag}"})
                    if not wf.dry_run:
                        if wf.click_mode == ClickMode.BACKGROUND:
                            hwnd = self._ensure_background_hwnd(wf)
                            if hwnd is None or not self._io.send_background_drag(
                                hwnd,
                                step.x,
                                step.y,
                                step.x2,
                                step.y2,
                                duration_ms=step.duration_ms,
                                button=step.button,
                            ):
                                aborted = True
                                break
                        else:
                            if not self._wait_if_outside_monitor(wf):
                                aborted = True
                                break
                            self._io.send_drag(
                                step.x,
                                step.y,
                                step.x2,
                                step.y2,
                                duration_ms=step.duration_ms,
                                button=step.button,
                            )
                elif step.step_type == StepType.KEY:
                    self._notify_log(f"[{step_tag}] {sim_tag}Tecla {step.key_name}")
                    if not wf.dry_run:
                        if wf.click_mode == ClickMode.BACKGROUND:
                            hwnd = self._ensure_background_hwnd(wf)
                            if hwnd is None or not self._io.send_background_key(hwnd, step.key_name):
                                aborted = True
                                break
                        else:
                            if not self._wait_if_outside_monitor(wf):
                                aborted = True
                                break
                            self._io.send_key(step.key_name)
                elif step.step_type == StepType.IMAGE:
                    keep_going, advance = self._execute_image_step(idx, step, wf, target_monitor, emit_hints)
                    if not keep_going:
                        aborted = True
                        break

                if single_idx is not None:
                    break

                if step.step_type != StepType.WAIT and step.delay_after_ms > 0:
                    delay_s = self.compute_wait_seconds(step.delay_after_ms, wf.jitter_ms)
                    if wf.dry_run:
                        delay_s = min(0.15, delay_s)
                    if not self._sleep_with_stop(delay_s):
                        aborted = True
                        break

                next_idx = idx + advance
                if wf.step_by_step:
                    will_loop_again = (wf.repeat_count == 0) or ((self.loop_count + 1) < wf.repeat_count)
                    if next_idx < len(steps):
                        if not self._wait_for_next_debug_step(next_idx, wf.step_hotkey):
                            aborted = True
                            break
                    elif will_loop_again:
                        if not self._wait_for_next_debug_step(0, wf.step_hotkey):
                            aborted = True
                            break

                idx = next_idx

            if aborted or self._stop_event.is_set() or self._shutdown_event.is_set():
                break

            if single_idx is not None:
                self._notify_log(f"Teste do passo #{single_idx + 1} concluído.")
                break

            with self._lock:
                self._loop_count += 1
                loops_now = self._loop_count
                hits_now = dict(self._image_hits)
            self._notify_stats(loops_now, hits_now)

            if wf.repeat_count > 0:
                remaining = max(0, wf.repeat_count - loops_now)
                if loops_now >= wf.repeat_count:
                    self._notify_log(
                        f"Concluído: {loops_now}/{wf.repeat_count} loop(s) executado(s) (faltam 0)."
                    )
                    break
                self._notify_log(f"Loop {loops_now}/{wf.repeat_count} concluído (faltam {remaining}).")
            else:
                self._notify_log(f"Loop {loops_now} concluído.")

        self._finish_from_worker()

    def _hotkey_loop(self) -> None:
        was_run_pressed = False
        was_rec_pressed = False
        was_step_pressed = False
        was_esc_pressed = False

        while not self._shutdown_event.is_set():
            wf = self.workflow
            with self._lock:
                paused = self._hotkeys_paused

            if not paused:
                if wf.stop_on_esc:
                    esc_pressed = self._io.is_vk_pressed(VK_ESCAPE)
                    if esc_pressed and not was_esc_pressed:
                        if self.is_running:
                            self._notify_log("Parado via ESC.")
                            self.stop()
                        if self._on_esc_pressed is not None:
                            try:
                                self._on_esc_pressed()
                            except Exception:
                                pass
                    was_esc_pressed = esc_pressed
                else:
                    was_esc_pressed = False

                run_pressed = self._io.is_hotkey_pressed(wf.run_hotkey)
                if run_pressed and not was_run_pressed:
                    self.toggle()
                was_run_pressed = run_pressed

                rec_pressed = self._io.is_hotkey_pressed(wf.record_hotkey)
                if rec_pressed and not was_rec_pressed and self._on_record_hotkey is not None:
                    try:
                        self._on_record_hotkey()
                    except Exception:
                        pass
                was_rec_pressed = rec_pressed

                step_pressed = self._io.is_hotkey_pressed(wf.step_hotkey)
                if step_pressed and not was_step_pressed and self.is_running:
                    self.step_next()
                was_step_pressed = step_pressed
            else:
                was_run_pressed = False
                was_rec_pressed = False
                was_step_pressed = False
                was_esc_pressed = False

            if self._shutdown_event.wait(0.015):
                break
