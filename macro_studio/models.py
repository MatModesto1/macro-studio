"""Modelos de passos, fluxos de macro e persistência em JSON."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


def get_app_dir() -> Path:
    """Retorna o diretório base do aplicativo (ao lado do .exe quando empacotado)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


class StepType(str, Enum):
    CLICK = "click"
    SCROLL = "scroll"
    DRAG = "drag"
    KEY = "key"
    WAIT = "wait"
    IMAGE = "image"


class MouseButton(str, Enum):
    LEFT = "left"
    RIGHT = "right"
    MIDDLE = "middle"


class ClickType(str, Enum):
    SINGLE = "single"
    DOUBLE = "double"


class ScrollDirection(str, Enum):
    DOWN = "down"
    UP = "up"


class MatchAction(str, Enum):
    CONTINUE = "continue"
    STOP = "stop"
    SKIP_NEXT = "skip_next"


class ClickMode(str, Enum):
    NORMAL = "normal"
    BACKGROUND = "background"


def _parse_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "sim"}:
            return True
        if lowered in {"false", "0", "no", "nao", "não"}:
            return False
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _parse_enum(enum_cls: type[Enum], value: Any, default: Enum) -> Any:
    if isinstance(value, enum_cls):
        return value
    try:
        return enum_cls(value)
    except ValueError:
        return default


STEP_TYPE_LABELS: dict[StepType, str] = {
    StepType.CLICK: "Clicar",
    StepType.SCROLL: "Scroll",
    StepType.DRAG: "Arrastar",
    StepType.KEY: "Tecla",
    StepType.WAIT: "Esperar",
    StepType.IMAGE: "Imagem",
}


@dataclass
class MacroStep:
    """Representa uma ação individual dentro de um fluxo de macro."""

    step_type: StepType = StepType.CLICK
    label: str = ""
    x: int = 0
    y: int = 0
    x2: int = 0
    y2: int = 0
    button: MouseButton = MouseButton.LEFT
    click_type: ClickType = ClickType.SINGLE
    use_position: bool = True
    scroll_direction: ScrollDirection = ScrollDirection.DOWN
    scroll_clicks: int = 5
    duration_ms: int = 300
    key_name: str = "ENTER"
    template_path: str = ""
    confidence: float = 0.85
    timeout_ms: int = 0
    click_on_match: bool = True
    offset_x: int = 0
    offset_y: int = 0
    if_found_action: MatchAction = MatchAction.CONTINUE
    if_found_skip: int = 1
    if_not_found_action: MatchAction = MatchAction.CONTINUE
    if_not_found_skip: int = 1
    delay_after_ms: int = 200

    def normalized(self) -> MacroStep:
        """Retorna uma cópia com valores saneados."""
        return MacroStep(
            step_type=_parse_enum(StepType, self.step_type, StepType.CLICK),
            label=str(self.label or "").strip(),
            x=int(self.x),
            y=int(self.y),
            x2=int(self.x2),
            y2=int(self.y2),
            button=_parse_enum(MouseButton, self.button, MouseButton.LEFT),
            click_type=_parse_enum(ClickType, self.click_type, ClickType.SINGLE),
            use_position=bool(self.use_position),
            scroll_direction=_parse_enum(ScrollDirection, self.scroll_direction, ScrollDirection.DOWN),
            scroll_clicks=max(1, min(100, int(self.scroll_clicks))),
            duration_ms=max(10, min(600_000, int(self.duration_ms))),
            key_name=str(self.key_name or "ENTER").strip().upper() or "ENTER",
            template_path=str(self.template_path or "").strip(),
            confidence=round(max(0.40, min(0.99, float(self.confidence))), 2),
            timeout_ms=max(0, min(300_000, int(self.timeout_ms))),
            click_on_match=bool(self.click_on_match),
            offset_x=int(self.offset_x),
            offset_y=int(self.offset_y),
            if_found_action=_parse_enum(MatchAction, self.if_found_action, MatchAction.CONTINUE),
            if_found_skip=max(1, min(100, int(self.if_found_skip))),
            if_not_found_action=_parse_enum(MatchAction, self.if_not_found_action, MatchAction.CONTINUE),
            if_not_found_skip=max(1, min(100, int(self.if_not_found_skip))),
            delay_after_ms=max(0, min(300_000, int(self.delay_after_ms))),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serializa o passo para dicionário JSON."""
        data = asdict(self.normalized())
        for key in (
            "step_type",
            "button",
            "click_type",
            "scroll_direction",
            "if_found_action",
            "if_not_found_action",
        ):
            val = data[key]
            if isinstance(val, Enum):
                data[key] = val.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> MacroStep:
        """Reconstrói um passo a partir de um dicionário com fallback seguro."""
        if not isinstance(data, dict):
            return cls()
        defaults = cls()
        step = cls(
            step_type=_parse_enum(StepType, data.get("step_type"), defaults.step_type),
            label=str(data.get("label", defaults.label) or ""),
            x=_parse_int(data.get("x"), defaults.x),
            y=_parse_int(data.get("y"), defaults.y),
            x2=_parse_int(data.get("x2"), defaults.x2),
            y2=_parse_int(data.get("y2"), defaults.y2),
            button=_parse_enum(MouseButton, data.get("button"), defaults.button),
            click_type=_parse_enum(ClickType, data.get("click_type"), defaults.click_type),
            use_position=_parse_bool(data.get("use_position"), defaults.use_position),
            scroll_direction=_parse_enum(ScrollDirection, data.get("scroll_direction"), defaults.scroll_direction),
            scroll_clicks=_parse_int(data.get("scroll_clicks"), defaults.scroll_clicks),
            duration_ms=_parse_int(data.get("duration_ms"), defaults.duration_ms),
            key_name=str(data.get("key_name", defaults.key_name) or defaults.key_name),
            template_path=str(data.get("template_path", defaults.template_path) or ""),
            confidence=_parse_float(data.get("confidence"), defaults.confidence),
            timeout_ms=_parse_int(data.get("timeout_ms"), defaults.timeout_ms),
            click_on_match=_parse_bool(data.get("click_on_match"), defaults.click_on_match),
            offset_x=_parse_int(data.get("offset_x"), defaults.offset_x),
            offset_y=_parse_int(data.get("offset_y"), defaults.offset_y),
            if_found_action=_parse_enum(MatchAction, data.get("if_found_action"), defaults.if_found_action),
            if_found_skip=_parse_int(data.get("if_found_skip"), defaults.if_found_skip),
            if_not_found_action=_parse_enum(MatchAction, data.get("if_not_found_action"), defaults.if_not_found_action),
            if_not_found_skip=_parse_int(data.get("if_not_found_skip"), defaults.if_not_found_skip),
            delay_after_ms=_parse_int(data.get("delay_after_ms"), defaults.delay_after_ms),
        )
        return step.normalized()

    def summary(self) -> str:
        """Retorna um resumo legível em português para exibir na lista de passos."""
        prefix = f"[{self.label}] " if self.label else ""
        if self.step_type == StepType.CLICK:
            btn = {"left": "Esq", "right": "Dir", "middle": "Meio"}[self.button.value]
            kind = "Duplo " if self.click_type == ClickType.DOUBLE else ""
            return f"{prefix}{kind}Clique {btn} em ({self.x}, {self.y}) • +{self.delay_after_ms}ms"
        if self.step_type == StepType.SCROLL:
            dir_txt = "Baixo" if self.scroll_direction == ScrollDirection.DOWN else "Cima"
            pos_txt = f" em ({self.x}, {self.y})" if self.use_position else " (cursor atual)"
            return f"{prefix}Scroll {dir_txt} x{self.scroll_clicks}{pos_txt} • +{self.delay_after_ms}ms"
        if self.step_type == StepType.DRAG:
            return f"{prefix}Arrastar ({self.x}, {self.y}) → ({self.x2}, {self.y2}) em {self.duration_ms}ms"
        if self.step_type == StepType.KEY:
            return f"{prefix}Tecla {self.key_name} • +{self.delay_after_ms}ms"
        if self.step_type == StepType.WAIT:
            return f"{prefix}Esperar {self.duration_ms} ms"
        if self.step_type == StepType.IMAGE:
            tpl = Path(self.template_path).name if self.template_path else "(sem imagem)"
            conf_pct = int(round(self.confidence * 100))
            if self.click_on_match:
                off = f" offset({self.offset_x:+d},{self.offset_y:+d})" if (self.offset_x or self.offset_y) else ""
                act = f"Clicar{off}"
            else:
                act = "Apenas checar"
            extra = ""
            if self.if_found_action == MatchAction.STOP:
                extra += " | Se achar: PARAR"
            elif self.if_found_action == MatchAction.SKIP_NEXT:
                extra += f" | Se achar: pular {self.if_found_skip}"
            if self.if_not_found_action == MatchAction.STOP:
                extra += " | Se faltar: PARAR"
            elif self.if_not_found_action == MatchAction.SKIP_NEXT:
                extra += f" | Se faltar: pular {self.if_not_found_skip}"
            return f"{prefix}{tpl} ({conf_pct}%) → {act}{extra}"
        return f"{prefix}{self.step_type.value}"


@dataclass
class MacroWorkflow:
    """Fluxo completo de automação com configurações globais de execução."""

    name: str = "Nova Macro"
    steps: list[MacroStep] = field(default_factory=list)
    repeat_count: int = 0
    jitter_ms: int = 40
    click_mode: ClickMode = ClickMode.NORMAL
    target_hwnd: int = 0
    target_window_title: str = ""
    monitor_device: str = ""
    pause_outside_monitor: bool = True
    run_hotkey: str = "F6"
    record_hotkey: str = "F8"
    step_hotkey: str = "F9"
    stop_on_esc: bool = True
    always_on_top: bool = False
    step_by_step: bool = False
    dry_run: bool = False

    def normalized(self) -> MacroWorkflow:
        return MacroWorkflow(
            name=str(self.name or "Nova Macro").strip() or "Nova Macro",
            steps=[step.normalized() for step in self.steps],
            repeat_count=max(0, min(10_000_000, int(self.repeat_count))),
            jitter_ms=max(0, min(10_000, int(self.jitter_ms))),
            click_mode=_parse_enum(ClickMode, self.click_mode, ClickMode.NORMAL),
            target_hwnd=max(0, int(self.target_hwnd)),
            target_window_title=str(self.target_window_title or "").strip(),
            monitor_device=str(self.monitor_device or "").strip(),
            pause_outside_monitor=bool(self.pause_outside_monitor),
            run_hotkey=str(self.run_hotkey or "F6").strip().upper() or "F6",
            record_hotkey=str(self.record_hotkey or "F8").strip().upper() or "F8",
            step_hotkey=str(self.step_hotkey or "F9").strip().upper() or "F9",
            stop_on_esc=bool(self.stop_on_esc),
            always_on_top=bool(self.always_on_top),
            step_by_step=bool(self.step_by_step),
            dry_run=bool(self.dry_run),
        )

    def to_dict(self) -> dict[str, Any]:
        norm = self.normalized()
        return {
            "name": norm.name,
            "steps": [step.to_dict() for step in norm.steps],
            "repeat_count": norm.repeat_count,
            "jitter_ms": norm.jitter_ms,
            "click_mode": norm.click_mode.value,
            "target_hwnd": norm.target_hwnd,
            "target_window_title": norm.target_window_title,
            "monitor_device": norm.monitor_device,
            "pause_outside_monitor": norm.pause_outside_monitor,
            "run_hotkey": norm.run_hotkey,
            "record_hotkey": norm.record_hotkey,
            "step_hotkey": norm.step_hotkey,
            "stop_on_esc": norm.stop_on_esc,
            "always_on_top": norm.always_on_top,
            "step_by_step": norm.step_by_step,
            "dry_run": norm.dry_run,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> MacroWorkflow:
        if not isinstance(data, dict):
            return cls()
        defaults = cls()
        raw_steps = data.get("steps", [])
        steps = [MacroStep.from_dict(item) for item in raw_steps] if isinstance(raw_steps, list) else []
        wf = cls(
            name=str(data.get("name", defaults.name) or defaults.name),
            steps=steps,
            repeat_count=_parse_int(data.get("repeat_count"), defaults.repeat_count),
            jitter_ms=_parse_int(data.get("jitter_ms"), defaults.jitter_ms),
            click_mode=_parse_enum(ClickMode, data.get("click_mode"), defaults.click_mode),
            target_hwnd=_parse_int(data.get("target_hwnd"), defaults.target_hwnd),
            target_window_title=str(data.get("target_window_title", defaults.target_window_title) or ""),
            monitor_device=str(data.get("monitor_device", defaults.monitor_device) or ""),
            pause_outside_monitor=_parse_bool(data.get("pause_outside_monitor"), defaults.pause_outside_monitor),
            run_hotkey=str(data.get("run_hotkey", defaults.run_hotkey) or defaults.run_hotkey),
            record_hotkey=str(data.get("record_hotkey", defaults.record_hotkey) or defaults.record_hotkey),
            step_hotkey=str(data.get("step_hotkey", defaults.step_hotkey) or defaults.step_hotkey),
            stop_on_esc=_parse_bool(data.get("stop_on_esc"), defaults.stop_on_esc),
            always_on_top=_parse_bool(data.get("always_on_top"), defaults.always_on_top),
            step_by_step=_parse_bool(data.get("step_by_step"), defaults.step_by_step),
            dry_run=_parse_bool(data.get("dry_run"), defaults.dry_run),
        )
        return wf.normalized()


def load_workflow(path: Path) -> MacroWorkflow:
    """Carrega um fluxo de arquivo JSON; retorna fluxo vazio padrão em caso de erro."""
    try:
        if not path.exists():
            return MacroWorkflow()
        raw = json.loads(path.read_text(encoding="utf-8"))
        wf = MacroWorkflow.from_dict(raw)
        # Handles de janela Win32 não sobrevivem entre sessões.
        wf.target_hwnd = 0
        return wf
    except Exception:
        return MacroWorkflow()


def format_loop_stats(loops_done: int, repeat_count: int, total_hits: int) -> str:
    """Formata o status de loops concluídos, restantes (quando finito) e imagens encontradas."""
    done = max(0, int(loops_done))
    target = max(0, int(repeat_count))
    hits = max(0, int(total_hits))
    if target > 0:
        remaining = max(0, target - done)
        return f"Loops: {done}/{target} (faltam {remaining}) • Imagens: {hits}"
    return f"Loops: {done} (∞) • Imagens: {hits}"


def save_workflow(workflow: MacroWorkflow, path: Path) -> None:
    """Salva um fluxo em disco em JSON formatado."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(workflow.to_dict(), indent=2, ensure_ascii=False)
    path.write_text(payload, encoding="utf-8")


def create_shop_refresh_example() -> MacroWorkflow:
    """Cria um fluxo modelo pronto para Secret Shop (Covenant + Mystic + Scroll + Refresh)."""
    buy_steps = [
        MacroStep(
            step_type=StepType.IMAGE,
            label="Achar Covenant (topo)",
            template_path="covenant.png",
            confidence=0.85,
            click_on_match=True,
            offset_x=520,
            offset_y=0,
            if_not_found_action=MatchAction.SKIP_NEXT,
            if_not_found_skip=2,
            delay_after_ms=150,
        ),
        MacroStep(step_type=StepType.WAIT, label="Abrir popup compra", duration_ms=450),
        MacroStep(
            step_type=StepType.IMAGE,
            label="Confirmar Covenant",
            template_path="confirmar_compra.png",
            confidence=0.85,
            timeout_ms=1500,
            click_on_match=True,
            delay_after_ms=350,
        ),
        MacroStep(
            step_type=StepType.IMAGE,
            label="Achar Mystic (topo)",
            template_path="mystic.png",
            confidence=0.85,
            click_on_match=True,
            offset_x=520,
            offset_y=0,
            if_not_found_action=MatchAction.SKIP_NEXT,
            if_not_found_skip=2,
            delay_after_ms=150,
        ),
        MacroStep(step_type=StepType.WAIT, label="Abrir popup compra", duration_ms=450),
        MacroStep(
            step_type=StepType.IMAGE,
            label="Confirmar Mystic",
            template_path="confirmar_compra.png",
            confidence=0.85,
            timeout_ms=1500,
            click_on_match=True,
            delay_after_ms=350,
        ),
    ]

    scroll_step = MacroStep(
        step_type=StepType.SCROLL,
        label="Rolar lista da loja",
        use_position=False,
        scroll_direction=ScrollDirection.DOWN,
        scroll_clicks=6,
        delay_after_ms=500,
    )

    bottom_buy_steps = [
        MacroStep(
            step_type=StepType.IMAGE,
            label="Achar Covenant (baixo)",
            template_path="covenant.png",
            confidence=0.85,
            click_on_match=True,
            offset_x=520,
            offset_y=0,
            if_not_found_action=MatchAction.SKIP_NEXT,
            if_not_found_skip=2,
            delay_after_ms=150,
        ),
        MacroStep(step_type=StepType.WAIT, label="Abrir popup compra", duration_ms=450),
        MacroStep(
            step_type=StepType.IMAGE,
            label="Confirmar Covenant",
            template_path="confirmar_compra.png",
            confidence=0.85,
            timeout_ms=1500,
            click_on_match=True,
            delay_after_ms=350,
        ),
        MacroStep(
            step_type=StepType.IMAGE,
            label="Achar Mystic (baixo)",
            template_path="mystic.png",
            confidence=0.85,
            click_on_match=True,
            offset_x=520,
            offset_y=0,
            if_not_found_action=MatchAction.SKIP_NEXT,
            if_not_found_skip=2,
            delay_after_ms=150,
        ),
        MacroStep(step_type=StepType.WAIT, label="Abrir popup compra", duration_ms=450),
        MacroStep(
            step_type=StepType.IMAGE,
            label="Confirmar Mystic",
            template_path="confirmar_compra.png",
            confidence=0.85,
            timeout_ms=1500,
            click_on_match=True,
            delay_after_ms=350,
        ),
    ]

    refresh_steps = [
        MacroStep(
            step_type=StepType.IMAGE,
            label="Parar se sem recursos",
            template_path="sem_skystone.png",
            confidence=0.88,
            click_on_match=False,
            if_found_action=MatchAction.STOP,
            delay_after_ms=100,
        ),
        MacroStep(
            step_type=StepType.IMAGE,
            label="Clicar Refresh",
            template_path="refresh.png",
            confidence=0.85,
            timeout_ms=1000,
            click_on_match=True,
            delay_after_ms=400,
        ),
        MacroStep(
            step_type=StepType.IMAGE,
            label="Confirmar Refresh",
            template_path="confirmar_refresh.png",
            confidence=0.85,
            timeout_ms=1500,
            click_on_match=True,
            delay_after_ms=900,
        ),
    ]

    return MacroWorkflow(
        name="Auto Refresh Loja (Exemplo)",
        steps=[*buy_steps, scroll_step, *bottom_buy_steps, *refresh_steps],
        repeat_count=0,
        jitter_ms=50,
    )
