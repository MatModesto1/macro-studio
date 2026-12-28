"""Interface gráfica moderna dark mode do Macro Studio."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Callable

from macro_studio.engine import MacroEngine
from macro_studio.models import (
    STEP_TYPE_LABELS,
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
from macro_studio.vision import MatchResult, find_template_on_screen, save_region_template
from macro_studio.win32_io import (
    SUPPORTED_KEY_NAMES,
    MonitorInfo,
    find_monitor_for_point,
    get_cursor_pos,
    get_monitor_by_device,
    get_virtual_screen_rect,
    get_window_at_point,
    list_monitors,
)

BG_PRIMARY = "#0F172A"
BG_CARD = "#1E293B"
BG_INPUT = "#0B1220"
BORDER_CARD = "#334155"
TEXT_PRIMARY = "#F8FAFC"
TEXT_MUTED = "#94A3B8"
ACCENT_BLUE = "#3B82F6"
ACCENT_BLUE_HOVER = "#2563EB"
STATUS_ACTIVE = "#10B981"
STATUS_ACTIVE_BG = "#064E3B"
STATUS_SIM = "#38BDF8"
STATUS_SIM_BG = "#0C4A6E"
STATUS_PAUSE = "#F59E0B"
STATUS_PAUSE_BG = "#451A03"
STATUS_STOP = "#EF4444"
STATUS_STOP_HOVER = "#DC2626"
STATUS_STOP_BG = "#450A0A"
BTN_NEUTRAL = "#334155"
BTN_NEUTRAL_HOVER = "#475569"

ALL_MONITORS_LABEL = "Todos os monitores"

BUTTON_LABELS = {"Esquerdo": MouseButton.LEFT, "Direito": MouseButton.RIGHT, "Meio": MouseButton.MIDDLE}
BUTTON_LABELS_REV = {v: k for k, v in BUTTON_LABELS.items()}

CLICK_TYPE_LABELS = {"Simples": ClickType.SINGLE, "Duplo": ClickType.DOUBLE}
CLICK_TYPE_LABELS_REV = {v: k for k, v in CLICK_TYPE_LABELS.items()}

SCROLL_DIR_LABELS = {"Baixo (Down)": ScrollDirection.DOWN, "Cima (Up)": ScrollDirection.UP}
SCROLL_DIR_LABELS_REV = {v: k for k, v in SCROLL_DIR_LABELS.items()}

MATCH_ACTION_LABELS = {
    "Continuar": MatchAction.CONTINUE,
    "Parar macro": MatchAction.STOP,
    "Pular próximos N passos": MatchAction.SKIP_NEXT,
}
MATCH_ACTION_LABELS_REV = {v: k for k, v in MATCH_ACTION_LABELS.items()}

STEP_LABELS_REV = {v: k for k, v in STEP_TYPE_LABELS.items()}

CLICK_MODE_LABELS = {
    "Normal (Move o cursor)": ClickMode.NORMAL,
    "Segundo plano (Não move o cursor)": ClickMode.BACKGROUND,
}
CLICK_MODE_LABELS_REV = {v: k for k, v in CLICK_MODE_LABELS.items()}


def _build_app_icon() -> tk.PhotoImage:
    icon = tk.PhotoImage(width=16, height=16)
    icon.put(BG_PRIMARY, to=(0, 0, 16, 16))
    icon.put(ACCENT_BLUE, to=(2, 2, 14, 14))
    icon.put(BG_PRIMARY, to=(4, 4, 12, 12))
    icon.put(STATUS_ACTIVE, to=(6, 6, 10, 10))
    return icon


class PointPickerOverlay(tk.Toplevel):
    """Overlay full-screen multi-monitor para capturar uma coordenada (X, Y)."""

    def __init__(
        self,
        master: tk.Misc,
        prompt: str,
        on_pick: Callable[[int, int], None],
        on_cancel: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master)
        self._on_pick = on_pick
        self._on_cancel = on_cancel
        self._closed = False
        self._after_id: str | None = None

        vx, vy, vw, vh = get_virtual_screen_rect()
        self.overrideredirect(True)
        self.geometry(f"{vw}x{vh}+{vx}+{vy}")
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.25)
        self.configure(bg=BG_PRIMARY, cursor="crosshair")

        banner = tk.Frame(self, bg=BG_CARD, highlightbackground=ACCENT_BLUE, highlightthickness=2)
        banner.place(relx=0.5, rely=0.14, anchor="center")

        tk.Label(banner, text=prompt, font=("Segoe UI", 12, "bold"), fg=TEXT_PRIMARY, bg=BG_CARD, padx=18, pady=8).pack()
        self._coord_lbl = tk.Label(banner, text="X: 0   Y: 0", font=("Consolas", 14, "bold"), fg=STATUS_ACTIVE, bg=BG_CARD)
        self._coord_lbl.pack()
        tk.Label(banner, text="ESC ou botão direito para cancelar", font=("Segoe UI", 9), fg=TEXT_MUTED, bg=BG_CARD, padx=18, pady=8).pack()

        self.bind("<Button-1>", self._handle_pick)
        self.bind("<Button-3>", self._handle_cancel)
        self.bind("<Escape>", self._handle_cancel)
        self.focus_force()
        self.grab_set()
        self._poll()

    def _poll(self) -> None:
        if self._closed:
            return
        x, y = get_cursor_pos()
        self._coord_lbl.configure(text=f"X: {x}   Y: {y}")
        self._after_id = self.after(20, self._poll)

    def _cleanup(self) -> None:
        self._closed = True
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass

    def _handle_pick(self, _event: tk.Event) -> None:
        x, y = get_cursor_pos()
        self._cleanup()
        self.master.after(40, lambda: self._on_pick(x, y))

    def _handle_cancel(self, _event: tk.Event | None = None) -> None:
        self._cleanup()
        if self._on_cancel is not None:
            self._on_cancel()


class RegionCaptureOverlay(tk.Toplevel):
    """Overlay para selecionar um retângulo da tela e salvar como template PNG."""

    def __init__(
        self,
        master: tk.Misc,
        on_captured: Callable[[tuple[int, int, int, int]], None],
        on_cancel: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master)
        self._on_captured = on_captured
        self._on_cancel = on_cancel
        self._vx, self._vy, vw, vh = get_virtual_screen_rect()
        self._start_screen: tuple[int, int] | None = None
        self._rect_id: int | None = None

        self.overrideredirect(True)
        self.geometry(f"{vw}x{vh}+{self._vx}+{self._vy}")
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.25)
        self.configure(bg=BG_PRIMARY, cursor="crosshair")

        self._canvas = tk.Canvas(self, bg=BG_PRIMARY, highlightthickness=0, cursor="crosshair")
        self._canvas.pack(fill="both", expand=True)

        banner = tk.Label(
            self,
            text="Clique e arraste para recortar a imagem • ESC ou botão direito para cancelar",
            font=("Segoe UI", 11, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
            highlightbackground=ACCENT_BLUE,
            highlightthickness=2,
            padx=16,
            pady=8,
        )
        banner.place(relx=0.5, rely=0.08, anchor="center")

        self._canvas.bind("<ButtonPress-1>", self._on_press)
        self._canvas.bind("<B1-Motion>", self._on_drag)
        self._canvas.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Button-3>", self._handle_cancel)
        self.bind("<Escape>", self._handle_cancel)
        self.focus_force()
        self.grab_set()

    def _cleanup(self) -> None:
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass

    def _on_press(self, _event: tk.Event) -> None:
        sx, sy = get_cursor_pos()
        self._start_screen = (sx, sy)
        cx, cy = sx - self._vx, sy - self._vy
        if self._rect_id is not None:
            self._canvas.delete(self._rect_id)
        self._rect_id = self._canvas.create_rectangle(
            cx, cy, cx, cy, outline=STATUS_ACTIVE, width=2, fill=ACCENT_BLUE, stipple="gray25"
        )

    def _on_drag(self, _event: tk.Event) -> None:
        if self._start_screen is None or self._rect_id is None:
            return
        sx, sy = get_cursor_pos()
        x1, y1 = self._start_screen[0] - self._vx, self._start_screen[1] - self._vy
        x2, y2 = sx - self._vx, sy - self._vy
        self._canvas.coords(self._rect_id, x1, y1, x2, y2)

    def _on_release(self, _event: tk.Event) -> None:
        if self._start_screen is None:
            self._handle_cancel()
            return
        ex, ey = get_cursor_pos()
        sx, sy = self._start_screen
        self._cleanup()
        bbox = (min(sx, ex), min(sy, ey), max(sx, ex), max(sy, ey))
        # Aguarda o overlay sair da tela antes do ImageGrab capturar os pixels reais.
        self.master.after(60, lambda: self._on_captured(bbox))

    def _handle_cancel(self, _event: tk.Event | None = None) -> None:
        self._cleanup()
        if self._on_cancel is not None:
            self._on_cancel()


class MatchHighlightOverlay(tk.Toplevel):
    """Destaca por 1.2s onde a imagem (ou melhor candidato) e o ponto de clique caem."""

    def __init__(
        self,
        master: tk.Misc,
        match: MatchResult,
        click_x: int,
        click_y: int,
        found: bool = True,
        label: str = "",
    ) -> None:
        super().__init__(master)
        vx, vy, vw, vh = get_virtual_screen_rect()
        self.overrideredirect(True)
        self.geometry(f"{vw}x{vh}+{vx}+{vy}")
        self.attributes("-topmost", True)
        self.attributes("-transparentcolor", "#010203")
        self.configure(bg="#010203")

        canvas = tk.Canvas(self, bg="#010203", highlightthickness=0)
        canvas.pack(fill="both", expand=True)

        box_color = STATUS_ACTIVE if found else STATUS_PAUSE
        rx1 = match.top_left_x - vx
        ry1 = match.top_left_y - vy
        rx2 = rx1 + max(8, match.width)
        ry2 = ry1 + max(8, match.height)
        canvas.create_rectangle(rx1, ry1, rx2, ry2, outline=box_color, width=3)

        if label:
            canvas.create_text(
                rx1,
                max(14, ry1 - 12),
                text=label,
                fill=box_color,
                anchor="w",
                font=("Segoe UI", 10, "bold"),
            )

        if found:
            cx = click_x - vx
            cy = click_y - vy
            canvas.create_oval(cx - 7, cy - 7, cx + 7, cy + 7, outline=STATUS_STOP, width=3)
            canvas.create_line(cx - 12, cy, cx + 12, cy, fill=STATUS_STOP, width=2)
            canvas.create_line(cx, cy - 12, cx, cy + 12, fill=STATUS_STOP, width=2)

        self.after(1200, self.destroy)


class PointHighlightOverlay(tk.Toplevel):
    """Destaca por ~1s um ponto de clique ou scroll durante simulação/debug."""

    def __init__(self, master: tk.Misc, x: int, y: int, label: str = "") -> None:
        super().__init__(master)
        vx, vy, vw, vh = get_virtual_screen_rect()
        self.overrideredirect(True)
        self.geometry(f"{vw}x{vh}+{vx}+{vy}")
        self.attributes("-topmost", True)
        self.attributes("-transparentcolor", "#010203")
        self.configure(bg="#010203")

        canvas = tk.Canvas(self, bg="#010203", highlightthickness=0)
        canvas.pack(fill="both", expand=True)

        cx = x - vx
        cy = y - vy
        canvas.create_oval(cx - 10, cy - 10, cx + 10, cy + 10, outline=STATUS_SIM, width=3)
        canvas.create_line(cx - 15, cy, cx + 15, cy, fill=STATUS_SIM, width=2)
        canvas.create_line(cx, cy - 15, cx, cy + 15, fill=STATUS_SIM, width=2)
        if label:
            canvas.create_text(
                cx + 14,
                cy - 12,
                text=label,
                fill=STATUS_SIM,
                anchor="w",
                font=("Segoe UI", 10, "bold"),
            )

        self.after(950, self.destroy)


class StepEditorDialog(tk.Toplevel):
    """Modal para criar ou editar um MacroStep."""

    def __init__(
        self,
        parent_app: MacroStudioApp,
        step: MacroStep | None = None,
        on_save: Callable[[MacroStep], None] | None = None,
    ) -> None:
        super().__init__(parent_app.root)
        self._app = parent_app
        self._on_save = on_save
        self._base = (step or MacroStep()).normalized()

        self.title("Editar Passo" if step is not None else "Adicionar Passo")
        self.configure(bg=BG_PRIMARY)
        self.resizable(False, False)
        self.transient(parent_app.root)
        self.grab_set()

        self.type_var = tk.StringVar(value=STEP_TYPE_LABELS[self._base.step_type])
        self.label_var = tk.StringVar(value=self._base.label)
        self.delay_after_var = tk.StringVar(value=str(self._base.delay_after_ms))

        self.x_var = tk.StringVar(value=str(self._base.x))
        self.y_var = tk.StringVar(value=str(self._base.y))
        self.x2_var = tk.StringVar(value=str(self._base.x2))
        self.y2_var = tk.StringVar(value=str(self._base.y2))
        self.button_var = tk.StringVar(value=BUTTON_LABELS_REV[self._base.button])
        self.click_type_var = tk.StringVar(value=CLICK_TYPE_LABELS_REV[self._base.click_type])
        self.use_pos_var = tk.BooleanVar(value=self._base.use_position)
        self.scroll_dir_var = tk.StringVar(value=SCROLL_DIR_LABELS_REV[self._base.scroll_direction])
        self.scroll_clicks_var = tk.StringVar(value=str(self._base.scroll_clicks))
        self.duration_var = tk.StringVar(value=str(self._base.duration_ms))
        self.key_var = tk.StringVar(value=self._base.key_name)

        self.template_var = tk.StringVar(value=self._base.template_path)
        self.confidence_var = tk.StringVar(value=str(int(round(self._base.confidence * 100))))
        self.timeout_var = tk.StringVar(value=str(self._base.timeout_ms))
        self.click_match_var = tk.BooleanVar(value=self._base.click_on_match)
        self.offset_x_var = tk.StringVar(value=str(self._base.offset_x))
        self.offset_y_var = tk.StringVar(value=str(self._base.offset_y))
        self.found_action_var = tk.StringVar(value=MATCH_ACTION_LABELS_REV[self._base.if_found_action])
        self.found_skip_var = tk.StringVar(value=str(self._base.if_found_skip))
        self.not_found_action_var = tk.StringVar(value=MATCH_ACTION_LABELS_REV[self._base.if_not_found_action])
        self.not_found_skip_var = tk.StringVar(value=str(self._base.if_not_found_skip))

        self._build_dialog()
        self._render_dynamic_fields()
        self.update_idletasks()
        px = parent_app.root.winfo_rootx() + 60
        py = parent_app.root.winfo_rooty() + 40
        self.geometry(f"+{px}+{py}")

    def _entry(self, parent: tk.Misc, var: tk.StringVar, width: int = 10) -> tk.Entry:
        return tk.Entry(
            parent,
            textvariable=var,
            width=width,
            font=("Segoe UI", 9),
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            highlightbackground=BORDER_CARD,
            highlightthickness=1,
            highlightcolor=ACCENT_BLUE,
        )

    def _btn(self, parent: tk.Misc, text: str, cmd: Callable[[], None], bg: str = BTN_NEUTRAL) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=cmd,
            font=("Segoe UI", 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=bg,
            activebackground=BTN_NEUTRAL_HOVER,
            activeforeground=TEXT_PRIMARY,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
        )

    def _build_dialog(self) -> None:
        root_frm = tk.Frame(self, bg=BG_PRIMARY, padx=16, pady=14)
        root_frm.pack(fill="both", expand=True)

        top_card = tk.Frame(root_frm, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1, padx=12, pady=10)
        top_card.pack(fill="x", pady=(0, 10))

        row1 = tk.Frame(top_card, bg=BG_CARD)
        row1.pack(fill="x")
        tk.Label(row1, text="Tipo de ação:", font=("Segoe UI", 9), fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
        type_cb = ttk.Combobox(
            row1,
            textvariable=self.type_var,
            values=list(STEP_TYPE_LABELS.values()),
            state="readonly",
            style="Dark.TCombobox",
            width=18,
        )
        type_cb.pack(side="left", padx=(8, 14))
        type_cb.bind("<<ComboboxSelected>>", lambda _e: self._render_dynamic_fields())

        tk.Label(row1, text="Nome (opcional):", font=("Segoe UI", 9), fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
        self._entry(row1, self.label_var, width=22).pack(side="left", padx=(6, 0), ipady=2)

        self._dynamic_card = tk.Frame(
            root_frm, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1, padx=12, pady=10
        )
        self._dynamic_card.pack(fill="x", pady=(0, 10))

        bottom_row = tk.Frame(root_frm, bg=BG_PRIMARY)
        bottom_row.pack(fill="x")

        tk.Label(bottom_row, text="Pausa após o passo (ms):", font=("Segoe UI", 9), fg=TEXT_MUTED, bg=BG_PRIMARY).pack(
            side="left"
        )
        self._entry(bottom_row, self.delay_after_var, width=8).pack(side="left", padx=(6, 0), ipady=2)

        self._btn(bottom_row, "Cancelar", self.destroy).pack(side="right", padx=(6, 0))
        self._btn(bottom_row, "Salvar Passo", self._handle_save, bg=ACCENT_BLUE).pack(side="right")

    def _render_dynamic_fields(self) -> None:
        for child in self._dynamic_card.winfo_children():
            child.destroy()

        stype = STEP_LABELS_REV[self.type_var.get()]

        if stype == StepType.CLICK:
            r1 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r1.pack(fill="x", pady=(0, 8))
            tk.Label(r1, text="X:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r1, self.x_var, 8).pack(side="left", padx=(4, 10), ipady=2)
            tk.Label(r1, text="Y:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r1, self.y_var, 8).pack(side="left", padx=(4, 10), ipady=2)
            self._btn(r1, "Capturar (X, Y)", lambda: self._pick_point(self.x_var, self.y_var)).pack(side="right")

            r2 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r2.pack(fill="x")
            tk.Label(r2, text="Botão:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            ttk.Combobox(
                r2, textvariable=self.button_var, values=list(BUTTON_LABELS.keys()), state="readonly", style="Dark.TCombobox", width=10
            ).pack(side="left", padx=(6, 14))
            tk.Label(r2, text="Tipo:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            ttk.Combobox(
                r2, textvariable=self.click_type_var, values=list(CLICK_TYPE_LABELS.keys()), state="readonly", style="Dark.TCombobox", width=10
            ).pack(side="left", padx=(6, 0))

        elif stype == StepType.SCROLL:
            r1 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r1.pack(fill="x", pady=(0, 8))
            tk.Label(r1, text="Direção:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            ttk.Combobox(
                r1, textvariable=self.scroll_dir_var, values=list(SCROLL_DIR_LABELS.keys()), state="readonly", style="Dark.TCombobox", width=14
            ).pack(side="left", padx=(6, 14))
            tk.Label(r1, text="Quantidade (cliques da roda):", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r1, self.scroll_clicks_var, 6).pack(side="left", padx=(6, 0), ipady=2)

            r2 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r2.pack(fill="x")
            tk.Checkbutton(
                r2,
                text="Mover mouse para (X, Y) antes de rolar:",
                variable=self.use_pos_var,
                fg=TEXT_PRIMARY,
                bg=BG_CARD,
                selectcolor=BG_INPUT,
                activebackground=BG_CARD,
                activeforeground=TEXT_PRIMARY,
                highlightthickness=0,
            ).pack(side="left")
            self._entry(r2, self.x_var, 7).pack(side="left", padx=(6, 4), ipady=2)
            self._entry(r2, self.y_var, 7).pack(side="left", padx=(0, 8), ipady=2)
            self._btn(r2, "Capturar", lambda: self._pick_point(self.x_var, self.y_var)).pack(side="right")

        elif stype == StepType.DRAG:
            r1 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r1.pack(fill="x", pady=(0, 6))
            tk.Label(r1, text="Início X/Y:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r1, self.x_var, 7).pack(side="left", padx=(6, 4), ipady=2)
            self._entry(r1, self.y_var, 7).pack(side="left", padx=(0, 8), ipady=2)
            self._btn(r1, "Capturar início", lambda: self._pick_point(self.x_var, self.y_var)).pack(side="right")

            r2 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r2.pack(fill="x", pady=(0, 6))
            tk.Label(r2, text="Fim X2/Y2:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r2, self.x2_var, 7).pack(side="left", padx=(6, 4), ipady=2)
            self._entry(r2, self.y2_var, 7).pack(side="left", padx=(0, 8), ipady=2)
            self._btn(r2, "Capturar fim", lambda: self._pick_point(self.x2_var, self.y2_var)).pack(side="right")

            r3 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r3.pack(fill="x")
            tk.Label(r3, text="Duração do arrasto (ms):", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r3, self.duration_var, 8).pack(side="left", padx=(6, 0), ipady=2)

        elif stype == StepType.KEY:
            r1 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r1.pack(fill="x")
            tk.Label(r1, text="Tecla:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            ttk.Combobox(
                r1, textvariable=self.key_var, values=SUPPORTED_KEY_NAMES, state="readonly", style="Dark.TCombobox", width=16
            ).pack(side="left", padx=(8, 0))

        elif stype == StepType.WAIT:
            r1 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r1.pack(fill="x")
            tk.Label(r1, text="Tempo de espera (ms):", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r1, self.duration_var, 10).pack(side="left", padx=(8, 0), ipady=2)

        elif stype == StepType.IMAGE:
            r1 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r1.pack(fill="x", pady=(0, 8))
            tk.Label(r1, text="Imagem:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            tpl_cb = ttk.Combobox(
                r1, textvariable=self.template_var, values=self._app.list_template_names(), style="Dark.TCombobox", width=22
            )
            tpl_cb.pack(side="left", padx=(6, 6))
            self._btn(r1, "Capturar da tela", lambda: self._capture_new_template(tpl_cb)).pack(side="left", padx=(0, 6))
            self._btn(r1, "Testar", self._test_current_template, bg=ACCENT_BLUE).pack(side="left")

            r2 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r2.pack(fill="x", pady=(0, 8))
            tk.Label(r2, text="Confiança (%):", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r2, self.confidence_var, 5).pack(side="left", padx=(4, 12), ipady=2)
            tk.Label(r2, text="Timeout (ms, 0=única):", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r2, self.timeout_var, 7).pack(side="left", padx=(4, 0), ipady=2)

            r3 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r3.pack(fill="x", pady=(0, 8))
            tk.Checkbutton(
                r3,
                text="Clicar quando encontrar",
                variable=self.click_match_var,
                fg=TEXT_PRIMARY,
                bg=BG_CARD,
                selectcolor=BG_INPUT,
                activebackground=BG_CARD,
                activeforeground=TEXT_PRIMARY,
                highlightthickness=0,
            ).pack(side="left")
            tk.Label(r3, text="Offset X:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left", padx=(12, 0))
            self._entry(r3, self.offset_x_var, 6).pack(side="left", padx=(4, 8), ipady=2)
            tk.Label(r3, text="Offset Y:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r3, self.offset_y_var, 6).pack(side="left", padx=(4, 0), ipady=2)

            r4 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r4.pack(fill="x", pady=(0, 6))
            tk.Label(r4, text="Se encontrar:", fg=TEXT_MUTED, bg=BG_CARD, width=14, anchor="w").pack(side="left")
            ttk.Combobox(
                r4, textvariable=self.found_action_var, values=list(MATCH_ACTION_LABELS.keys()), state="readonly", style="Dark.TCombobox", width=22
            ).pack(side="left", padx=(4, 8))
            tk.Label(r4, text="Pular:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r4, self.found_skip_var, 4).pack(side="left", padx=(4, 0), ipady=2)

            r5 = tk.Frame(self._dynamic_card, bg=BG_CARD)
            r5.pack(fill="x")
            tk.Label(r5, text="Se NÃO achar:", fg=TEXT_MUTED, bg=BG_CARD, width=14, anchor="w").pack(side="left")
            ttk.Combobox(
                r5, textvariable=self.not_found_action_var, values=list(MATCH_ACTION_LABELS.keys()), state="readonly", style="Dark.TCombobox", width=22
            ).pack(side="left", padx=(4, 8))
            tk.Label(r5, text="Pular:", fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
            self._entry(r5, self.not_found_skip_var, 4).pack(side="left", padx=(4, 0), ipady=2)

    def _pick_point(self, var_x: tk.StringVar, var_y: tk.StringVar) -> None:
        self.withdraw()
        self._app.root.withdraw()

        def done(x: int, y: int) -> None:
            var_x.set(str(x))
            var_y.set(str(y))
            self._app.root.deiconify()
            self.deiconify()
            self.focus_force()

        def cancel() -> None:
            self._app.root.deiconify()
            self.deiconify()
            self.focus_force()

        PointPickerOverlay(self._app.root, "Clique para capturar a coordenada", on_pick=done, on_cancel=cancel)

    def _capture_new_template(self, combo: ttk.Combobox) -> None:
        name = self._app.capture_template_interactive(parent_dialog=self)
        if name:
            combo.configure(values=self._app.list_template_names())
            self.template_var.set(name)

    def _test_current_template(self) -> None:
        try:
            conf = max(40, min(99, int(self.confidence_var.get()))) / 100.0
            ox = int(self.offset_x_var.get())
            oy = int(self.offset_y_var.get())
        except ValueError:
            messagebox.showerror("Valor inválido", "Verifique os campos numéricos de confiança/offset.", parent=self)
            return
        self._app.test_template_by_name(self.template_var.get(), conf, ox, oy, parent_win=self)

    def _handle_save(self) -> None:
        try:
            stype = STEP_LABELS_REV[self.type_var.get()]
            step = MacroStep(
                step_type=stype,
                label=self.label_var.get().strip(),
                x=int(self.x_var.get() or 0),
                y=int(self.y_var.get() or 0),
                x2=int(self.x2_var.get() or 0),
                y2=int(self.y2_var.get() or 0),
                button=BUTTON_LABELS.get(self.button_var.get(), MouseButton.LEFT),
                click_type=CLICK_TYPE_LABELS.get(self.click_type_var.get(), ClickType.SINGLE),
                use_position=bool(self.use_pos_var.get()),
                scroll_direction=SCROLL_DIR_LABELS.get(self.scroll_dir_var.get(), ScrollDirection.DOWN),
                scroll_clicks=int(self.scroll_clicks_var.get() or 5),
                duration_ms=int(self.duration_var.get() or 300),
                key_name=self.key_var.get().strip().upper() or "ENTER",
                template_path=self.template_var.get().strip(),
                confidence=int(self.confidence_var.get() or 85) / 100.0,
                timeout_ms=int(self.timeout_var.get() or 0),
                click_on_match=bool(self.click_match_var.get()),
                offset_x=int(self.offset_x_var.get() or 0),
                offset_y=int(self.offset_y_var.get() or 0),
                if_found_action=MATCH_ACTION_LABELS.get(self.found_action_var.get(), MatchAction.CONTINUE),
                if_found_skip=int(self.found_skip_var.get() or 1),
                if_not_found_action=MATCH_ACTION_LABELS.get(self.not_found_action_var.get(), MatchAction.CONTINUE),
                if_not_found_skip=int(self.not_found_skip_var.get() or 1),
                delay_after_ms=int(self.delay_after_var.get() or 0),
            ).normalized()
        except ValueError:
            messagebox.showerror("Valor inválido", "Preencha apenas números inteiros nos campos numéricos.", parent=self)
            return

        if self._on_save is not None:
            self._on_save(step)
        self.destroy()


class MacroStudioApp:
    """Janela principal do Macro Studio."""

    def __init__(
        self,
        app_dir: Path | None = None,
        start_listener: bool = True,
    ) -> None:
        self._app_dir = app_dir or get_app_dir()
        self._templates_dir = self._app_dir / "templates"
        self._macros_dir = self._app_dir / "macros"
        self._autosave_path = self._macros_dir / "ultimo_fluxo.json"
        self._templates_dir.mkdir(parents=True, exist_ok=True)
        self._macros_dir.mkdir(parents=True, exist_ok=True)

        self._workflow = load_workflow(self._autosave_path)

        self.root = tk.Tk()
        self.root.title("Macro Studio — Gravador e Visão Computacional")
        self.root.configure(bg=BG_PRIMARY)
        self.root.minsize(920, 650)

        self._closed = False
        self._icon = _build_app_icon()
        self.root.iconphoto(True, self._icon)

        self._monitors: list[MonitorInfo] = []
        self._monitor_label_to_device: dict[str, str] = {ALL_MONITORS_LABEL: ""}

        self.recorder = ActionRecorder(
            record_delays=True,
            on_step_recorded=self._on_recorder_step,
        )
        self.engine = MacroEngine(
            workflow=self._workflow,
            templates_dir=self._templates_dir,
            on_state_change=self._on_engine_state,
            on_pause_change=self._on_engine_pause,
            on_step_active=self._on_engine_step_active,
            on_log=self._on_engine_log,
            on_stats=self._on_engine_stats,
            on_record_hotkey=self._on_record_hotkey_from_thread,
            on_esc_pressed=self._on_esc_from_thread,
            on_debug_wait=self._on_engine_debug_wait,
            on_visual_hint=self._on_engine_visual_hint,
        )

        self._init_styles()
        self._init_vars()
        self._build_ui()
        self._refresh_monitors(selected_device=self._workflow.monitor_device)
        self._refresh_target_window_label()
        self._refresh_steps_tree()
        self._refresh_templates_list()
        self._apply_always_on_top()
        self._center_window(980, 690)

        self.root.protocol("WM_DELETE_WINDOW", self.close)

        if start_listener:
            self.engine.start_hotkey_listener()

    def _init_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "Dark.TCombobox",
            fieldbackground=BG_INPUT,
            background=BTN_NEUTRAL,
            foreground=TEXT_PRIMARY,
            bordercolor=BORDER_CARD,
            arrowcolor=TEXT_PRIMARY,
            padding=4,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", BG_INPUT)],
            foreground=[("readonly", TEXT_PRIMARY)],
        )
        style.configure(
            "Dark.Treeview",
            background=BG_INPUT,
            fieldbackground=BG_INPUT,
            foreground=TEXT_PRIMARY,
            bordercolor=BORDER_CARD,
            rowheight=26,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Dark.Treeview.Heading",
            background=BG_CARD,
            foreground=TEXT_MUTED,
            bordercolor=BORDER_CARD,
            font=("Segoe UI", 9, "bold"),
        )
        style.map("Dark.Treeview", background=[("selected", ACCENT_BLUE)], foreground=[("selected", TEXT_PRIMARY)])

        self.root.option_add("*TCombobox*Listbox.background", BG_CARD)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT_PRIMARY)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_BLUE)

    def _init_vars(self) -> None:
        self.workflow_name_var = tk.StringVar(value=self._workflow.name)
        self.repeat_var = tk.StringVar(value=str(self._workflow.repeat_count))
        self.jitter_var = tk.StringVar(value=str(self._workflow.jitter_ms))
        self.click_mode_var = tk.StringVar(value=CLICK_MODE_LABELS_REV[self._workflow.click_mode])
        self.target_window_var = tk.StringVar(value="")
        self.monitor_var = tk.StringVar(value=ALL_MONITORS_LABEL)
        self.pause_outside_var = tk.BooleanVar(value=self._workflow.pause_outside_monitor)
        self.stop_esc_var = tk.BooleanVar(value=self._workflow.stop_on_esc)
        self.always_on_top_var = tk.BooleanVar(value=self._workflow.always_on_top)
        self.step_by_step_var = tk.BooleanVar(value=self._workflow.step_by_step)
        self.dry_run_var = tk.BooleanVar(value=self._workflow.dry_run)
        self.record_delays_var = tk.BooleanVar(value=True)
        self._last_loops = 0
        self._last_hits: dict[str, int] = {}
        self.stats_var = tk.StringVar(value=format_loop_stats(0, self._workflow.repeat_count, 0))
        self.repeat_var.trace_add("write", lambda *_: self._on_repeat_changed())

    def _btn(self, parent: tk.Misc, text: str, cmd: Callable[[], None], bg: str = BTN_NEUTRAL, pady: int = 4) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=cmd,
            font=("Segoe UI", 9, "bold"),
            fg=TEXT_PRIMARY,
            bg=bg,
            activebackground=BTN_NEUTRAL_HOVER,
            activeforeground=TEXT_PRIMARY,
            relief="flat",
            padx=10,
            pady=pady,
            cursor="hand2",
        )

    def _entry(self, parent: tk.Misc, var: tk.StringVar, width: int = 8) -> tk.Entry:
        return tk.Entry(
            parent,
            textvariable=var,
            width=width,
            font=("Segoe UI", 9),
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            highlightbackground=BORDER_CARD,
            highlightthickness=1,
            highlightcolor=ACCENT_BLUE,
            justify="center",
        )

    def _build_ui(self) -> None:
        main = tk.Frame(self.root, bg=BG_PRIMARY, padx=14, pady=12)
        main.pack(fill="both", expand=True)

        # Cabeçalho
        header = tk.Frame(main, bg=BG_PRIMARY)
        header.pack(fill="x", pady=(0, 10))

        tk.Label(header, text="Macro Studio", font=("Segoe UI", 17, "bold"), fg=TEXT_PRIMARY, bg=BG_PRIMARY).pack(
            side="left"
        )

        self._entry(header, self.workflow_name_var, width=26).pack(side="left", padx=(14, 10), ipady=3)
        self._btn(header, "Abrir", self._open_workflow_dialog).pack(side="left", padx=(0, 4))
        self._btn(header, "Salvar", self._save_workflow_dialog).pack(side="left", padx=(0, 4))
        self._btn(header, "Modelo: Auto Refresh Loja", self._load_shop_example, bg=ACCENT_BLUE).pack(side="left")

        self._status_pill = tk.Label(
            header,
            text="● PARADO",
            font=("Segoe UI", 9, "bold"),
            fg=STATUS_STOP,
            bg=STATUS_STOP_BG,
            padx=12,
            pady=5,
        )
        self._status_pill.pack(side="right")

        # Corpo em 2 colunas
        body = tk.Frame(main, bg=BG_PRIMARY)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        # Coluna esquerda: passos + gravador
        left_card = tk.Frame(body, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1, padx=10, pady=10)
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left_card.rowconfigure(1, weight=1)
        left_card.columnconfigure(0, weight=1)

        left_top = tk.Frame(left_card, bg=BG_CARD)
        left_top.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        tk.Label(left_top, text="Passos da Macro", font=("Segoe UI", 10, "bold"), fg=TEXT_PRIMARY, bg=BG_CARD).pack(
            side="left"
        )
        tk.Label(left_top, textvariable=self.stats_var, font=("Segoe UI", 8), fg=ACCENT_BLUE, bg=BG_CARD).pack(
            side="right"
        )

        tree_frame = tk.Frame(left_card, bg=BG_CARD)
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)

        self._tree = ttk.Treeview(
            tree_frame,
            columns=("idx", "tipo", "detalhes"),
            show="headings",
            style="Dark.Treeview",
            selectmode="browse",
        )
        self._tree.heading("idx", text="#")
        self._tree.heading("tipo", text="Tipo")
        self._tree.heading("detalhes", text="Ação / Parâmetros")
        self._tree.column("idx", width=36, anchor="center", stretch=False)
        self._tree.column("tipo", width=78, anchor="center", stretch=False)
        self._tree.column("detalhes", width=400, anchor="w")
        self._tree.grid(row=0, column=0, sticky="nsew")
        self._tree.bind("<Double-1>", lambda _e: self._edit_selected_step())

        scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self._tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self._tree.configure(yscrollcommand=scroll.set)

        actions_row = tk.Frame(left_card, bg=BG_CARD)
        actions_row.grid(row=2, column=0, sticky="ew", pady=(8, 4))
        self._btn(actions_row, "+ Passo", self._add_step, bg=ACCENT_BLUE).pack(side="left", padx=(0, 4))
        self._btn(actions_row, "Editar", self._edit_selected_step).pack(side="left", padx=(0, 4))
        self._btn(actions_row, "↑", lambda: self._move_selected(-1)).pack(side="left", padx=(0, 4))
        self._btn(actions_row, "↓", lambda: self._move_selected(1)).pack(side="left", padx=(0, 4))
        self._btn(actions_row, "Duplicar", self._duplicate_selected).pack(side="left", padx=(0, 4))
        self._btn(actions_row, "Remover", self._remove_selected).pack(side="left", padx=(0, 4))
        self._btn(actions_row, "Limpar", self._clear_steps).pack(side="right")

        rec_row = tk.Frame(left_card, bg=BG_CARD)
        rec_row.grid(row=3, column=0, sticky="ew", pady=(4, 0))
        self._record_btn = self._btn(rec_row, "● Gravar Ações (F8)", self.toggle_recording, bg=STATUS_STOP)
        self._record_btn.pack(side="left")
        self._test_step_btn = self._btn(rec_row, "▶ Testar 1 Passo", self._handle_run_single_step, bg=BTN_NEUTRAL)
        self._test_step_btn.pack(side="left", padx=(6, 0))
        tk.Checkbutton(
            rec_row,
            text="Gravar pausas entre ações",
            variable=self.record_delays_var,
            font=("Segoe UI", 8),
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=TEXT_PRIMARY,
            highlightthickness=0,
        ).pack(side="left", padx=(10, 0))

        # Coluna direita: configurações + templates + log
        right_col = tk.Frame(body, bg=BG_PRIMARY)
        right_col.grid(row=0, column=1, sticky="nsew")
        right_col.rowconfigure(2, weight=1)
        right_col.columnconfigure(0, weight=1)

        # Card Execução e Monitor
        cfg_card = tk.Frame(right_col, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1, padx=10, pady=9)
        cfg_card.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        tk.Label(cfg_card, text="Execução e Monitor", font=("Segoe UI", 10, "bold"), fg=TEXT_PRIMARY, bg=BG_CARD).pack(
            anchor="w", pady=(0, 6)
        )

        r_cfg1 = tk.Frame(cfg_card, bg=BG_CARD)
        r_cfg1.pack(fill="x", pady=(0, 6))
        tk.Label(r_cfg1, text="Repetições (0=∞):", font=("Segoe UI", 8), fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
        self._entry(r_cfg1, self.repeat_var, 6).pack(side="left", padx=(4, 12), ipady=2)
        tk.Label(r_cfg1, text="Jitter (± ms):", font=("Segoe UI", 8), fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
        self._entry(r_cfg1, self.jitter_var, 6).pack(side="left", padx=(4, 0), ipady=2)

        r_mode = tk.Frame(cfg_card, bg=BG_CARD)
        r_mode.pack(fill="x", pady=(0, 6))
        tk.Label(r_mode, text="Modo:", font=("Segoe UI", 8), fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
        self._click_mode_combo = ttk.Combobox(
            r_mode,
            textvariable=self.click_mode_var,
            values=list(CLICK_MODE_LABELS.keys()),
            state="readonly",
            style="Dark.TCombobox",
        )
        self._click_mode_combo.pack(side="left", fill="x", expand=True, padx=(6, 4))
        self._click_mode_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_click_mode_changed())
        self._btn(r_mode, "Capturar Janela", self._capture_target_window, bg=ACCENT_BLUE, pady=2).pack(side="right")

        self._target_win_label = tk.Label(
            cfg_card,
            textvariable=self.target_window_var,
            font=("Segoe UI", 8),
            fg=TEXT_MUTED,
            bg=BG_CARD,
            anchor="w",
        )
        self._target_win_label.pack(fill="x", pady=(0, 6))

        r_mon = tk.Frame(cfg_card, bg=BG_CARD)
        r_mon.pack(fill="x", pady=(0, 6))
        tk.Label(r_mon, text="Monitor alvo:", font=("Segoe UI", 8), fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")
        self._monitor_combo = ttk.Combobox(
            r_mon, textvariable=self.monitor_var, values=[ALL_MONITORS_LABEL], state="readonly", style="Dark.TCombobox"
        )
        self._monitor_combo.pack(side="left", fill="x", expand=True, padx=(6, 4))
        self._monitor_combo.bind("<<ComboboxSelected>>", lambda _e: self._sync_workflow_settings())
        self._btn(r_mon, "↻", lambda: self._refresh_monitors(keep_current=True), pady=2).pack(side="right")

        r_chk = tk.Frame(cfg_card, bg=BG_CARD)
        r_chk.pack(fill="x")
        self._pause_outside_chk = tk.Checkbutton(
            r_chk,
            text="Pausar fora do monitor",
            variable=self.pause_outside_var,
            command=self._sync_workflow_settings,
            font=("Segoe UI", 8),
            fg=TEXT_PRIMARY,
            bg=BG_CARD,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=TEXT_PRIMARY,
            highlightthickness=0,
        )
        self._pause_outside_chk.pack(side="left", padx=(0, 8))
        for text, var, cmd in [
            ("Parar com ESC", self.stop_esc_var, self._sync_workflow_settings),
            ("Sempre no topo", self.always_on_top_var, self._on_always_on_top_toggled),
        ]:
            tk.Checkbutton(
                r_chk,
                text=text,
                variable=var,
                command=cmd,
                font=("Segoe UI", 8),
                fg=TEXT_PRIMARY,
                bg=BG_CARD,
                selectcolor=BG_INPUT,
                activebackground=BG_CARD,
                activeforeground=TEXT_PRIMARY,
                highlightthickness=0,
            ).pack(side="left", padx=(0, 8))

        r_dbg = tk.Frame(cfg_card, bg=BG_CARD)
        r_dbg.pack(fill="x", pady=(4, 0))
        for text, var in [
            ("Modo Passo a Passo (F9)", self.step_by_step_var),
            ("Simular sem clicar (Dry Run)", self.dry_run_var),
        ]:
            tk.Checkbutton(
                r_dbg,
                text=text,
                variable=var,
                command=self._sync_workflow_settings,
                font=("Segoe UI", 8, "bold"),
                fg=STATUS_SIM,
                bg=BG_CARD,
                selectcolor=BG_INPUT,
                activebackground=BG_CARD,
                activeforeground=STATUS_SIM,
                highlightthickness=0,
            ).pack(side="left", padx=(0, 10))

        # Card Templates de Imagem
        tpl_card = tk.Frame(right_col, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1, padx=10, pady=9)
        tpl_card.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        tk.Label(tpl_card, text="Imagens (templates/*.png)", font=("Segoe UI", 10, "bold"), fg=TEXT_PRIMARY, bg=BG_CARD).pack(
            anchor="w", pady=(0, 6)
        )

        self._tpl_listbox = tk.Listbox(
            tpl_card,
            height=5,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            selectbackground=ACCENT_BLUE,
            relief="flat",
            highlightbackground=BORDER_CARD,
            highlightthickness=1,
            font=("Segoe UI", 9),
        )
        self._tpl_listbox.pack(fill="x", pady=(0, 6))

        tpl_btns = tk.Frame(tpl_card, bg=BG_CARD)
        tpl_btns.pack(fill="x")
        self._btn(tpl_btns, "Capturar Imagem", lambda: self.capture_template_interactive(), bg=ACCENT_BLUE).pack(
            side="left", padx=(0, 4)
        )
        self._btn(tpl_btns, "Testar na Tela", self._test_selected_template).pack(side="left", padx=(0, 4))
        self._btn(tpl_btns, "Remover", self._delete_selected_template).pack(side="right")

        # Card Log ao Vivo
        log_card = tk.Frame(right_col, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1, padx=10, pady=9)
        log_card.grid(row=2, column=0, sticky="nsew")
        log_card.rowconfigure(1, weight=1)
        log_card.columnconfigure(0, weight=1)
        log_hdr = tk.Frame(log_card, bg=BG_CARD)
        log_hdr.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        tk.Label(log_hdr, text="Log ao Vivo", font=("Segoe UI", 10, "bold"), fg=TEXT_PRIMARY, bg=BG_CARD).pack(
            side="left"
        )
        self._btn(log_hdr, "Limpar", self._clear_log, pady=1).pack(side="right")
        self._log_text = tk.Text(
            log_card,
            height=8,
            bg=BG_INPUT,
            fg=TEXT_MUTED,
            relief="flat",
            highlightbackground=BORDER_CARD,
            highlightthickness=1,
            font=("Consolas", 8),
            state="disabled",
            wrap="word",
        )
        self._log_text.grid(row=1, column=0, sticky="nsew")

        # Rodapé
        footer = tk.Frame(main, bg=BG_PRIMARY)
        footer.pack(fill="x", pady=(10, 0))
        footer.columnconfigure(0, weight=1)
        footer.columnconfigure(1, weight=1)
        footer.columnconfigure(2, weight=1)

        self._run_btn = self._btn(footer, "▶ Executar Macro (F6)", self._handle_start, bg=ACCENT_BLUE, pady=9)
        self._run_btn.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self._next_step_btn = self._btn(footer, "⏭ Próximo Passo (F9)", self._handle_next_step, bg=BTN_NEUTRAL, pady=9)
        self._next_step_btn.configure(state="disabled")
        self._next_step_btn.grid(row=0, column=1, sticky="ew", padx=(3, 3))

        self._stop_btn = self._btn(footer, "■ Parar (F6)", self._handle_stop, bg=BTN_NEUTRAL, pady=9)
        self._stop_btn.configure(state="disabled")
        self._stop_btn.grid(row=0, column=2, sticky="ew", padx=(6, 0))

    def _center_window(self, width: int, height: int) -> None:
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = max(0, (sw - width) // 2)
        y = max(0, (sh - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def list_template_names(self) -> list[str]:
        if not self._templates_dir.exists():
            return []
        return sorted(p.name for p in self._templates_dir.glob("*.png"))

    def _refresh_templates_list(self) -> None:
        self._tpl_listbox.delete(0, "end")
        for name in self.list_template_names():
            self._tpl_listbox.insert("end", name)

    def _refresh_monitors(self, selected_device: str = "", keep_current: bool = False) -> None:
        if keep_current:
            selected_device = self._monitor_label_to_device.get(self.monitor_var.get(), "")
        self._monitors = list_monitors()
        self._monitor_label_to_device = {ALL_MONITORS_LABEL: ""}
        labels = [ALL_MONITORS_LABEL]
        selected_label = ALL_MONITORS_LABEL
        for mon in self._monitors:
            labels.append(mon.label)
            self._monitor_label_to_device[mon.label] = mon.device
            if selected_device and mon.device == selected_device:
                selected_label = mon.label
        self._monitor_combo.configure(values=labels)
        self.monitor_var.set(selected_label)
        self._sync_workflow_settings()

    def _refresh_steps_tree(self, select_idx: int | None = None) -> None:
        self._tree.delete(*self._tree.get_children())
        for i, step in enumerate(self._workflow.steps):
            self._tree.insert("", "end", iid=str(i), values=(i + 1, STEP_TYPE_LABELS[step.step_type], step.summary()))
        if select_idx is not None and 0 <= select_idx < len(self._workflow.steps):
            iid = str(select_idx)
            self._tree.selection_set(iid)
            self._tree.see(iid)
        self.engine.update_workflow(self._workflow)

    def _selected_index(self) -> int | None:
        sel = self._tree.selection()
        if not sel:
            return None
        try:
            return int(sel[0])
        except ValueError:
            return None

    def _on_repeat_changed(self) -> None:
        try:
            repeat = max(0, int(self.repeat_var.get() or 0))
        except ValueError:
            return
        self._workflow.repeat_count = repeat
        self.engine.update_workflow(self._workflow)
        if not self.engine.is_running:
            self._last_loops = 0
            self._last_hits = {}
        self._render_stats(self._last_loops, self._last_hits)

    def _on_click_mode_changed(self) -> None:
        self._sync_workflow_settings()
        self._refresh_target_window_label()

    def _refresh_target_window_label(self) -> None:
        mode = CLICK_MODE_LABELS.get(self.click_mode_var.get(), ClickMode.NORMAL)
        if mode == ClickMode.BACKGROUND:
            self._pause_outside_chk.configure(state="disabled")
        else:
            self._pause_outside_chk.configure(state="normal")

        if self._workflow.target_hwnd > 0 and self._workflow.target_window_title:
            title = self._workflow.target_window_title
            if len(title) > 38:
                title = f"{title[:35]}..."
            self.target_window_var.set(f"Janela alvo: {title} (pronta)")
            self._target_win_label.configure(fg=STATUS_ACTIVE)
        elif mode == ClickMode.BACKGROUND:
            self.target_window_var.set("Clique em 'Capturar Janela' para escolher a janela do jogo.")
            self._target_win_label.configure(fg=STATUS_PAUSE)
        else:
            self.target_window_var.set("Modo normal: usa cursor físico (ou selecione 2º plano acima).")
            self._target_win_label.configure(fg=TEXT_MUTED)

    def _capture_target_window(self) -> None:
        self.engine.set_hotkeys_paused(True)
        self.root.withdraw()

        def on_pick(x: int, y: int) -> None:
            win = get_window_at_point(x, y)
            mon = find_monitor_for_point(x, y, self._monitors)
            self.root.deiconify()
            self._apply_always_on_top()

            if win is not None:
                self._workflow.target_hwnd = win.hwnd
                self._workflow.target_window_title = win.title
                self._workflow.click_mode = ClickMode.BACKGROUND
                self.click_mode_var.set(CLICK_MODE_LABELS_REV[ClickMode.BACKGROUND])
                if mon is not None:
                    self.monitor_var.set(mon.label)
                self._sync_workflow_settings()
                self._refresh_target_window_label()
                mon_txt = f" (Monitor {mon.index})" if mon is not None else ""
                self._append_log(
                    f"Janela alvo capturada: '{win.title}'{mon_txt}. Você pode usar o outro monitor livremente!"
                )
            else:
                self._append_log("Nenhuma janela válida encontrada nesse ponto.")

            self.engine.set_hotkeys_paused(False)

        def on_cancel() -> None:
            self.root.deiconify()
            self._apply_always_on_top()
            self.engine.set_hotkeys_paused(False)

        PointPickerOverlay(
            self.root,
            "Clique sobre a janela alvo (ex: Epic Seven) para rodar em 2º plano",
            on_pick=on_pick,
            on_cancel=on_cancel,
        )

    def _sync_workflow_settings(self) -> bool:
        try:
            repeat = max(0, int(self.repeat_var.get() or 0))
            jitter = max(0, int(self.jitter_var.get() or 0))
        except ValueError:
            self._append_log("Repetições e Jitter devem ser números inteiros.")
            return False

        self._workflow.name = self.workflow_name_var.get().strip() or "Nova Macro"
        self._workflow.repeat_count = repeat
        self._workflow.jitter_ms = jitter
        self._workflow.click_mode = CLICK_MODE_LABELS.get(self.click_mode_var.get(), ClickMode.NORMAL)
        self._workflow.monitor_device = self._monitor_label_to_device.get(self.monitor_var.get(), "")
        self._workflow.pause_outside_monitor = bool(self.pause_outside_var.get())
        self._workflow.stop_on_esc = bool(self.stop_esc_var.get())
        self._workflow.always_on_top = bool(self.always_on_top_var.get())
        self._workflow.step_by_step = bool(self.step_by_step_var.get())
        self._workflow.dry_run = bool(self.dry_run_var.get())
        self.engine.update_workflow(self._workflow)
        self._render_stats(self._last_loops, self._last_hits)
        return True

    def _on_always_on_top_toggled(self) -> None:
        self._sync_workflow_settings()
        self._apply_always_on_top()

    def _apply_always_on_top(self) -> None:
        try:
            self.root.attributes("-topmost", bool(self.always_on_top_var.get()))
        except Exception:
            pass

    def _add_step(self) -> None:
        def on_save(step: MacroStep) -> None:
            idx = self._selected_index()
            insert_at = (idx + 1) if idx is not None else len(self._workflow.steps)
            self._workflow.steps.insert(insert_at, step)
            self._refresh_steps_tree(select_idx=insert_at)

        StepEditorDialog(self, step=None, on_save=on_save)

    def _edit_selected_step(self) -> None:
        idx = self._selected_index()
        if idx is None or not (0 <= idx < len(self._workflow.steps)):
            return

        def on_save(step: MacroStep) -> None:
            self._workflow.steps[idx] = step
            self._refresh_steps_tree(select_idx=idx)

        StepEditorDialog(self, step=self._workflow.steps[idx], on_save=on_save)

    def _move_selected(self, delta: int) -> None:
        idx = self._selected_index()
        if idx is None:
            return
        new_idx = idx + delta
        if not (0 <= new_idx < len(self._workflow.steps)):
            return
        steps = self._workflow.steps
        steps[idx], steps[new_idx] = steps[new_idx], steps[idx]
        self._refresh_steps_tree(select_idx=new_idx)

    def _duplicate_selected(self) -> None:
        idx = self._selected_index()
        if idx is None:
            return
        copy_step = MacroStep.from_dict(self._workflow.steps[idx].to_dict())
        self._workflow.steps.insert(idx + 1, copy_step)
        self._refresh_steps_tree(select_idx=idx + 1)

    def _remove_selected(self) -> None:
        idx = self._selected_index()
        if idx is None:
            return
        del self._workflow.steps[idx]
        next_idx = min(idx, len(self._workflow.steps) - 1)
        self._refresh_steps_tree(select_idx=next_idx if next_idx >= 0 else None)

    def _clear_steps(self) -> None:
        if not self._workflow.steps:
            return
        if messagebox.askyesno("Limpar passos", "Deseja remover todos os passos da macro atual?", parent=self.root):
            self._workflow.steps.clear()
            self._refresh_steps_tree()

    def _load_shop_example(self) -> None:
        if self._workflow.steps and not messagebox.askyesno(
            "Carregar modelo",
            "Substituir os passos atuais pelo modelo 'Auto Refresh Loja (Exemplo)'?",
            parent=self.root,
        ):
            return
        example = create_shop_refresh_example()
        example.monitor_device = self._monitor_label_to_device.get(self.monitor_var.get(), "")
        example.click_mode = self._workflow.click_mode
        example.target_hwnd = self._workflow.target_hwnd
        example.target_window_title = self._workflow.target_window_title
        self._workflow = example
        self.workflow_name_var.set(example.name)
        self.repeat_var.set(str(example.repeat_count))
        self.jitter_var.set(str(example.jitter_ms))
        self._last_loops = 0
        self._last_hits = {}
        self._render_stats(0, {})
        self._refresh_target_window_label()
        self._refresh_steps_tree(select_idx=0)
        self._append_log("Modelo 'Auto Refresh Loja' carregado. Capture as imagens em templates/*.png e ajuste o offset.")

    def _open_workflow_dialog(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Abrir Macro",
            initialdir=str(self._macros_dir),
            filetypes=[("Arquivos JSON", "*.json")],
        )
        if not path:
            return
        loaded = load_workflow(Path(path))
        self._workflow = loaded
        self.workflow_name_var.set(loaded.name)
        self.repeat_var.set(str(loaded.repeat_count))
        self.jitter_var.set(str(loaded.jitter_ms))
        self.click_mode_var.set(CLICK_MODE_LABELS_REV[loaded.click_mode])
        self.pause_outside_var.set(loaded.pause_outside_monitor)
        self.stop_esc_var.set(loaded.stop_on_esc)
        self.always_on_top_var.set(loaded.always_on_top)
        self.step_by_step_var.set(loaded.step_by_step)
        self.dry_run_var.set(loaded.dry_run)
        self._refresh_monitors(selected_device=loaded.monitor_device)
        self._refresh_target_window_label()
        self._apply_always_on_top()
        self._last_loops = 0
        self._last_hits = {}
        self._render_stats(0, {})
        self._refresh_steps_tree()
        self._append_log(f"Macro carregada: {Path(path).name}")

    def _save_workflow_dialog(self) -> None:
        if not self._sync_workflow_settings():
            return
        default_name = f"{self._workflow.name.lower().replace(' ', '_')}.json"
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Salvar Macro",
            initialdir=str(self._macros_dir),
            initialfile=default_name,
            defaultextension=".json",
            filetypes=[("Arquivos JSON", "*.json")],
        )
        if not path:
            return
        save_workflow(self._workflow, Path(path))
        self._append_log(f"Macro salva em {Path(path).name}")

    def capture_template_interactive(self, parent_dialog: tk.Toplevel | None = None) -> str | None:
        raw_name = simpledialog.askstring(
            "Nome da imagem",
            "Nome do recorte (ex: covenant, mystic, refresh, confirmar_compra):",
            parent=parent_dialog or self.root,
        )
        if not raw_name or not raw_name.strip():
            return None

        clean = "".join(ch for ch in raw_name.strip() if ch.isalnum() or ch in ("_", "-", "."))
        if not clean:
            return None
        if not clean.lower().endswith(".png"):
            clean += ".png"
        out_path = self._templates_dir / clean

        result_holder: dict[str, str | None] = {"name": None}
        done_var = tk.BooleanVar(value=False)

        self.engine.set_hotkeys_paused(True)
        if parent_dialog is not None:
            parent_dialog.withdraw()
        self.root.withdraw()

        def on_captured(bbox: tuple[int, int, int, int]) -> None:
            try:
                save_region_template(bbox, out_path)
                result_holder["name"] = clean
                self._append_log(f"Imagem salva: {clean}")
            except Exception as exc:
                self._append_log(f"Erro ao capturar imagem: {exc}")
            finally:
                self.root.deiconify()
                if parent_dialog is not None:
                    parent_dialog.deiconify()
                    parent_dialog.focus_force()
                self._refresh_templates_list()
                self.engine.set_hotkeys_paused(False)
                done_var.set(True)

        def on_cancel() -> None:
            self.root.deiconify()
            if parent_dialog is not None:
                parent_dialog.deiconify()
                parent_dialog.focus_force()
            self.engine.set_hotkeys_paused(False)
            done_var.set(True)

        RegionCaptureOverlay(self.root, on_captured=on_captured, on_cancel=on_cancel)
        self.root.wait_variable(done_var)
        return result_holder["name"]

    def _test_selected_template(self) -> None:
        sel = self._tpl_listbox.curselection()
        if not sel:
            self._append_log("Selecione uma imagem na lista para testar.")
            return
        name = self._tpl_listbox.get(sel[0])
        self.test_template_by_name(name, confidence=0.80, offset_x=0, offset_y=0)

    def test_template_by_name(
        self,
        name: str,
        confidence: float = 0.85,
        offset_x: int = 0,
        offset_y: int = 0,
        parent_win: tk.Misc | None = None,
    ) -> None:
        if not name:
            return
        tpl_path = self._templates_dir / name
        if not tpl_path.exists():
            messagebox.showerror("Arquivo não encontrado", f"Imagem não encontrada: {name}", parent=parent_win or self.root)
            return

        dev = self._monitor_label_to_device.get(self.monitor_var.get(), "")
        mon = get_monitor_by_device(dev, self._monitors) if dev else None

        self.root.withdraw()
        if parent_win is not None and parent_win is not self.root:
            parent_win.withdraw()
        self.root.update()
        self.root.after(120)

        try:
            match = find_template_on_screen(tpl_path, confidence=confidence, monitor=mon)
        finally:
            self.root.deiconify()
            if parent_win is not None and parent_win is not self.root:
                parent_win.deiconify()

        pct = int(round(match.confidence * 100))
        if match.found:
            cx = match.center_x + offset_x
            cy = match.center_y + offset_y
            self._append_log(
                f"✓ Teste '{name}': encontrada ({pct}%) em ({match.center_x}, {match.center_y}), clique em ({cx}, {cy})."
            )
            MatchHighlightOverlay(self.root, match, cx, cy, found=True, label=f"{name} ({pct}%)")
        else:
            self._append_log(
                f"• Teste '{name}': não encontrada (melhor: {pct}% em ({match.center_x}, {match.center_y}))."
            )
            if match.width > 0:
                MatchHighlightOverlay(
                    self.root,
                    match,
                    match.center_x,
                    match.center_y,
                    found=False,
                    label=f"Melhor: {pct}%",
                )

    def _delete_selected_template(self) -> None:
        sel = self._tpl_listbox.curselection()
        if not sel:
            return
        name = self._tpl_listbox.get(sel[0])
        if messagebox.askyesno("Remover imagem", f"Excluir o arquivo '{name}' de templates/?", parent=self.root):
            try:
                (self._templates_dir / name).unlink(missing_ok=True)
                self._refresh_templates_list()
            except Exception as exc:
                self._append_log(f"Erro ao remover '{name}': {exc}")

    def toggle_recording(self) -> None:
        if self.engine.is_running:
            return
        if self.recorder.is_recording:
            captured = self.recorder.stop()
            if captured:
                self._workflow.steps.extend(captured)
                self._refresh_steps_tree(select_idx=len(self._workflow.steps) - 1)
            self._record_btn.configure(text="● Gravar Ações (F8)", bg=STATUS_STOP)
            self._status_pill.configure(text="● PARADO", fg=STATUS_STOP, bg=STATUS_STOP_BG)
            self._append_log(f"Gravação encerrada: {len(captured)} passo(s) adicionado(s).")
        else:
            self.recorder.record_delays = bool(self.record_delays_var.get())
            self.recorder.start()
            self._record_btn.configure(text="■ Parar Gravação (F8)", bg=STATUS_PAUSE)
            self._status_pill.configure(text="● GRAVANDO", fg=STATUS_PAUSE, bg=STATUS_PAUSE_BG)
            self._append_log("Gravando cliques, arrastos, scroll e teclas... Aperte F8 ou ESC para finalizar.")

    def _on_recorder_step(self, step: MacroStep) -> None:
        if self._closed:
            return
        self.root.after(0, lambda s=step: self._append_log(f"Gravado: {s.summary()}"))

    def _on_record_hotkey_from_thread(self) -> None:
        if self._closed:
            return
        self.root.after(0, self.toggle_recording)

    def _on_esc_from_thread(self) -> None:
        if self._closed:
            return
        self.root.after(0, lambda: self.toggle_recording() if self.recorder.is_recording else None)

    def _handle_start(self) -> None:
        if self.recorder.is_recording:
            self.toggle_recording()
        if not self._sync_workflow_settings():
            return
        self.engine.start()

    def _handle_run_single_step(self) -> None:
        if self.recorder.is_recording:
            self.toggle_recording()
        if not self._sync_workflow_settings():
            return
        idx = self._selected_index()
        if idx is None:
            self._append_log("Selecione um passo na tabela para testar.")
            return
        self.engine.run_single_step(idx)

    def _handle_next_step(self) -> None:
        self.engine.step_next()

    def _handle_stop(self) -> None:
        self.engine.stop()

    def _on_engine_state(self, running: bool) -> None:
        if not self._closed:
            self.root.after(0, lambda r=running: self._render_running_state(r))

    def _on_engine_pause(self, paused: bool) -> None:
        if not self._closed:
            self.root.after(0, lambda p=paused: self._render_pause_state(p))

    def _on_engine_debug_wait(self, waiting: bool, next_idx: int) -> None:
        if not self._closed:
            self.root.after(0, lambda w=waiting, i=next_idx: self._render_debug_wait(w, i))

    def _on_engine_visual_hint(self, payload: dict[str, Any]) -> None:
        if not self._closed:
            self.root.after(0, lambda p=payload: self._render_visual_hint(p))

    def _on_engine_step_active(self, idx: int) -> None:
        if not self._closed:
            self.root.after(0, lambda i=idx: self._highlight_step(i))

    def _on_engine_log(self, msg: str) -> None:
        if not self._closed:
            self.root.after(0, lambda m=msg: self._append_log(m))

    def _on_engine_stats(self, loops: int, hits: dict[str, int]) -> None:
        if not self._closed:
            self.root.after(0, lambda l=loops, h=hits: self._render_stats(l, h))

    def _running_pill_text(self) -> tuple[str, str, str]:
        if self._workflow.dry_run:
            return ("● SIMULANDO (DRY RUN)", STATUS_SIM, STATUS_SIM_BG)
        if self._workflow.click_mode == ClickMode.BACKGROUND:
            return ("● 2º PLANO", STATUS_ACTIVE, STATUS_ACTIVE_BG)
        return ("● EXECUTANDO", STATUS_ACTIVE, STATUS_ACTIVE_BG)

    def _render_running_state(self, running: bool) -> None:
        if self._closed:
            return
        if running:
            text, fg, bg = self._running_pill_text()
            self._status_pill.configure(text=text, fg=fg, bg=bg)
            self._run_btn.configure(state="disabled", bg=BTN_NEUTRAL)
            self._test_step_btn.configure(state="disabled", bg=BTN_NEUTRAL)
            self._stop_btn.configure(state="normal", bg=STATUS_STOP)
        else:
            self._status_pill.configure(text="● PARADO", fg=STATUS_STOP, bg=STATUS_STOP_BG)
            self._run_btn.configure(state="normal", bg=ACCENT_BLUE)
            self._test_step_btn.configure(state="normal", bg=BTN_NEUTRAL)
            self._next_step_btn.configure(state="disabled", bg=BTN_NEUTRAL)
            self._stop_btn.configure(state="disabled", bg=BTN_NEUTRAL)

    def _render_pause_state(self, paused: bool) -> None:
        if self._closed or not self.engine.is_running:
            return
        if paused:
            self._status_pill.configure(text="● PAUSADO (OUTRO MONITOR)", fg=STATUS_PAUSE, bg=STATUS_PAUSE_BG)
        elif self.engine.is_waiting_step:
            self._status_pill.configure(text="● DEBUG (AGUARDANDO F9)", fg=STATUS_PAUSE, bg=STATUS_PAUSE_BG)
        else:
            text, fg, bg = self._running_pill_text()
            self._status_pill.configure(text=text, fg=fg, bg=bg)

    def _render_debug_wait(self, waiting: bool, next_idx: int) -> None:
        if self._closed or not self.engine.is_running:
            return
        if waiting:
            self._next_step_btn.configure(state="normal", bg=STATUS_PAUSE)
            self._status_pill.configure(text="● DEBUG (AGUARDANDO F9)", fg=STATUS_PAUSE, bg=STATUS_PAUSE_BG)
            if next_idx >= 0:
                self._highlight_step(next_idx)
        else:
            self._next_step_btn.configure(state="disabled", bg=BTN_NEUTRAL)
            text, fg, bg = self._running_pill_text()
            self._status_pill.configure(text=text, fg=fg, bg=bg)

    def _render_visual_hint(self, payload: dict[str, Any]) -> None:
        if self._closed:
            return
        kind = payload.get("kind")
        if kind == "match":
            match = payload.get("match")
            if isinstance(match, MatchResult):
                MatchHighlightOverlay(
                    self.root,
                    match,
                    int(payload.get("click_x", match.center_x)),
                    int(payload.get("click_y", match.center_y)),
                    found=bool(payload.get("found", True)),
                    label=str(payload.get("label", "")),
                )
        elif kind == "point":
            PointHighlightOverlay(
                self.root,
                int(payload.get("x", 0)),
                int(payload.get("y", 0)),
                label=str(payload.get("label", "")),
            )

    def _clear_log(self) -> None:
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.configure(state="disabled")

    def _highlight_step(self, idx: int) -> None:
        if self._closed:
            return
        if idx >= 0 and self._tree.exists(str(idx)):
            self._tree.selection_set(str(idx))
            self._tree.see(str(idx))

    def _render_stats(self, loops: int, hits: dict[str, int]) -> None:
        if self._closed:
            return
        self._last_loops = int(loops)
        self._last_hits = dict(hits)
        total_hits = sum(hits.values())
        self.stats_var.set(format_loop_stats(loops, self._workflow.repeat_count, total_hits))

    def _append_log(self, message: str) -> None:
        if self._closed:
            return
        self._log_text.configure(state="normal")
        self._log_text.insert("end", f"{message}\n")
        self._log_text.see("end")
        self._log_text.configure(state="disabled")

    def run(self) -> None:
        self.root.mainloop()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self.recorder.is_recording:
                self.recorder.stop()
        except Exception:
            pass
        try:
            self._sync_workflow_settings()
            save_workflow(self._workflow, self._autosave_path)
        except Exception:
            pass
        self.engine.shutdown()
        try:
            self.root.destroy()
        except Exception:
            pass
