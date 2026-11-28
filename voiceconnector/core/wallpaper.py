"""
Fond d'écran de VoiceConnector (sans Qt) : copie de l'image choisie dans %APPDATA%/VoiceConnector,
réglages d'assombrissement et d'opacité des panneaux.

L'image est copiée sous un nom fixe (`background.png`…) : elle reste valable même si l'original est
déplacé ou supprimé. La config ne garde que ce nom, dans `ui.background_image`, comme l'ancienne
interface : les deux écrans (principal et réglages complets) partagent donc le même fond.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from core import config

log = logging.getLogger(__name__)

STEM = "background"
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif")
IMAGE_FILTER = "Images (" + " ".join(f"*{ext}" for ext in IMAGE_EXTENSIONS) + ")"

DEFAULT_DARKNESS = 0.45          # assombrissement de l'image (0 : image telle quelle)
MAX_DARKNESS = 0.90
DEFAULT_PANEL_OPACITY = 1.0
MIN_PANEL_OPACITY = 0.40         # en dessous, le texte devient illisible sur une image claire
GLASS_OPACITY = 0.78             # opacité proposée au premier fond d'écran : on voit l'image à travers


def clamp_darkness(value) -> float:
    try:
        return max(0.0, min(MAX_DARKNESS, float(value)))
    except (TypeError, ValueError):
        return DEFAULT_DARKNESS


def clamp_opacity(value) -> float:
    try:
        return max(MIN_PANEL_OPACITY, min(1.0, float(value)))
    except (TypeError, ValueError):
        return DEFAULT_PANEL_OPACITY


def is_image(path: str | Path) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTENSIONS


def current(cfg: dict) -> Path | None:
    """L'image d'arrière-plan choisie, ou None (pas d'image, ou fichier disparu)."""
    path = config.resolve_path((cfg.get("ui") or {}).get("background_image"), base=config.app_data_dir())
    return path if path is not None and path.is_file() else None


def remove_files(keep: Path | None = None) -> None:
    """Supprime les images de fond copiées (toutes, sauf `keep`)."""
    for old in config.app_data_dir().glob(f"{STEM}.*"):
        if keep is None or old != keep:
            try:
                old.unlink(missing_ok=True)
            except OSError as exc:
                log.warning("Ancien fond d'écran non supprimé (%s) : %s", old, exc)


def install(source: str | Path) -> str:
    """Copie `source` dans le dossier de données, remplace l'ancien fond et renvoie le nom du fichier
    à écrire dans `ui.background_image`."""
    source = Path(source)
    target = config.app_data_dir() / f"{STEM}{source.suffix.lower()}"
    if source.resolve() != target.resolve():
        shutil.copyfile(source, target)       # d'abord la copie : si elle échoue, l'ancien fond reste en place
    remove_files(keep=target)                 # puis le fond d'une autre extension (background.jpg…)
    return target.name
