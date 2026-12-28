"""Captura de tela multi-monitor e reconhecimento de imagens via OpenCV."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import ImageGrab

from macro_studio.win32_io import MonitorInfo, get_virtual_screen_rect


@dataclass(frozen=True)
class MatchResult:
    """Resultado de uma busca por template na tela."""

    found: bool
    confidence: float
    center_x: int = 0
    center_y: int = 0
    top_left_x: int = 0
    top_left_y: int = 0
    width: int = 0
    height: int = 0


def capture_screen_bgr(bbox: tuple[int, int, int, int]) -> np.ndarray:
    """Captura uma região da tela (suporta coordenadas negativas) em BGR."""
    img = ImageGrab.grab(bbox=bbox, all_screens=True)
    rgb = np.array(img)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def load_template_bgr(path: Path) -> np.ndarray:
    """Lê um arquivo de imagem suportando caminhos Unicode no Windows."""
    raw = np.fromfile(str(path), dtype=np.uint8)
    if raw.size == 0:
        raise ValueError(f"Arquivo de imagem vazio: {path}")
    img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Não foi possível decodificar a imagem: {path}")
    return img


def save_region_template(bbox: tuple[int, int, int, int], output_path: Path) -> Path:
    """Captura uma região retangular da tela e salva como PNG."""
    x1, y1, x2, y2 = bbox
    left, right = sorted((int(x1), int(x2)))
    top, bottom = sorted((int(y1), int(y2)))
    if right - left < 4 or bottom - top < 4:
        raise ValueError("A região selecionada é muito pequena (mínimo 4x4 px).")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
    img.save(str(output_path), format="PNG")
    return output_path


def match_template_in_image(
    screen_bgr: np.ndarray,
    template_bgr: np.ndarray,
    confidence: float = 0.85,
    origin_x: int = 0,
    origin_y: int = 0,
) -> MatchResult:
    """Executa cv2.matchTemplate e retorna coordenadas absolutas da tela."""
    if screen_bgr.size == 0 or template_bgr.size == 0:
        return MatchResult(found=False, confidence=0.0)

    sh, sw = screen_bgr.shape[:2]
    th, tw = template_bgr.shape[:2]
    if th > sh or tw > sw:
        return MatchResult(found=False, confidence=0.0, width=tw, height=th)

    result = cv2.matchTemplate(screen_bgr, template_bgr, cv2.TM_CCOEFF_NORMED)
    _min_val, max_val, _min_loc, max_loc = cv2.minMaxLoc(result)

    score = float(max_val)
    top_left_x = int(origin_x + max_loc[0])
    top_left_y = int(origin_y + max_loc[1])
    center_x = top_left_x + (tw // 2)
    center_y = top_left_y + (th // 2)

    return MatchResult(
        found=score >= float(confidence),
        confidence=score,
        center_x=center_x,
        center_y=center_y,
        top_left_x=top_left_x,
        top_left_y=top_left_y,
        width=tw,
        height=th,
    )


def find_template_on_screen(
    template_path: Path,
    confidence: float = 0.85,
    monitor: MonitorInfo | None = None,
) -> MatchResult:
    """Captura o monitor alvo (ou toda a área virtual) e procura o template."""
    template_bgr = load_template_bgr(template_path)
    if monitor is not None:
        bbox = monitor.bbox
    else:
        vx, vy, vw, vh = get_virtual_screen_rect()
        bbox = (vx, vy, vx + vw, vy + vh)

    screen_bgr = capture_screen_bgr(bbox)
    return match_template_in_image(
        screen_bgr,
        template_bgr,
        confidence=confidence,
        origin_x=bbox[0],
        origin_y=bbox[1],
    )


class OpenCVVisionBackend:
    """Backend de visão computacional injetado na MacroEngine."""

    def find_template(
        self,
        template_path: Path,
        confidence: float = 0.85,
        monitor: MonitorInfo | None = None,
    ) -> MatchResult:
        return find_template_on_screen(
            template_path,
            confidence=confidence,
            monitor=monitor,
        )
