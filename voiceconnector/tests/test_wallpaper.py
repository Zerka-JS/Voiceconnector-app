"""Fond d'écran (sans Qt) : copie dans %APPDATA%/VoiceConnector, remplacement, réglages bornés."""

from pathlib import Path

import pytest

from core import config, wallpaper


def image(directory: Path, name: str, content: bytes = b"data") -> Path:
    path = directory / name
    path.write_bytes(content)
    return path


def test_install_copies_the_image_under_a_fixed_name(tmp_path, appdata):
    source = image(tmp_path, "Mon Paysage.PNG", b"one")
    name = wallpaper.install(source)
    assert name == "background.png"
    assert (config.app_data_dir() / name).read_bytes() == b"one"
    assert source.read_bytes() == b"one"                     # l'original n'est pas touché


def test_install_replaces_the_previous_wallpaper_even_with_another_extension(tmp_path, appdata):
    wallpaper.install(image(tmp_path, "a.png", b"png"))
    name = wallpaper.install(image(tmp_path, "b.jpg", b"jpg"))
    assert name == "background.jpg"
    assert sorted(p.name for p in config.app_data_dir().glob("background.*")) == ["background.jpg"]


def test_install_same_file_again_keeps_it(tmp_path, appdata):
    name = wallpaper.install(image(tmp_path, "a.png", b"png"))
    target = config.app_data_dir() / name
    assert wallpaper.install(target) == name                 # choisir l'image déjà copiée ne la supprime pas
    assert target.read_bytes() == b"png"


def test_failed_copy_keeps_the_old_wallpaper(tmp_path, appdata):
    wallpaper.install(image(tmp_path, "a.png", b"old"))
    with pytest.raises(OSError):
        wallpaper.install(tmp_path / "n_existe_pas.jpg")
    assert (config.app_data_dir() / "background.png").read_bytes() == b"old"


def test_current_resolves_the_config_value(tmp_path, appdata):
    cfg = {"ui": {"background_image": ""}}
    assert wallpaper.current(cfg) is None
    cfg["ui"]["background_image"] = wallpaper.install(image(tmp_path, "a.png"))
    assert wallpaper.current(cfg) == config.app_data_dir() / "background.png"
    wallpaper.remove_files()
    assert wallpaper.current(cfg) is None                    # fichier disparu : pas d'image, pas d'erreur
    assert wallpaper.current({}) is None


def test_clamps_keep_values_readable():
    assert wallpaper.clamp_darkness(-1) == 0.0
    assert wallpaper.clamp_darkness(5) == wallpaper.MAX_DARKNESS
    assert wallpaper.clamp_darkness("n'importe quoi") == wallpaper.DEFAULT_DARKNESS
    assert wallpaper.clamp_opacity(0.0) == wallpaper.MIN_PANEL_OPACITY
    assert wallpaper.clamp_opacity(2) == 1.0
    assert wallpaper.clamp_opacity(None) == wallpaper.DEFAULT_PANEL_OPACITY


def test_image_extensions():
    assert wallpaper.is_image("x/Photo.JPG") and wallpaper.is_image("a.webp")
    assert not wallpaper.is_image("notes.txt")
    assert "*.png" in wallpaper.IMAGE_FILTER
