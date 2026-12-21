"""Installed layout: light UI venv + heavy engine venv. Dev tree keeps one shared .venv."""
from __future__ import annotations

import json
import logging
import os
import shutil
import sys
from pathlib import Path

from slysh.paths import install_root, project_root

UI_VENV_DIR = ".venv"
ENGINE_VENV_DIR = ".venv-engine"
ENGINE_VENV_PREFIX = ".venv-engine-"
RUNTIME_MANIFEST = "runtime-env.json"


def use_split_engine_venv() -> bool:
    from slysh.release_version import installed_app_layout

    return installed_app_layout()


def ui_venv_dir() -> Path:
    return install_root() / UI_VENV_DIR


def engine_venv_dir() -> Path:
    return install_root() / ENGINE_VENV_DIR


def engine_venv_dir_for_fingerprint(fingerprint: str) -> Path:
    safe = "".join(c for c in fingerprint.lower() if c in "0123456789abcdef")[:16]
    if not safe:
        safe = "default"
    return install_root() / f"{ENGINE_VENV_PREFIX}{safe}"


def resolve_engine_venv_target() -> Path:
    from slysh.updates import uv_lock_fingerprint

    fp = uv_lock_fingerprint()
    if fp:
        return engine_venv_dir_for_fingerprint(fp)
    return engine_venv_dir()


def active_engine_venv_dir() -> Path:
    manifest = read_runtime_manifest()
    name = str(manifest.get("active_engine_venv") or "").strip()
    if name:
        candidate = install_root() / name
        if _venv_python(candidate).is_file():
            return candidate
    legacy = engine_venv_dir()
    if _venv_python(legacy).is_file():
        return legacy
    return resolve_engine_venv_target()


def _venv_python(venv_root: Path) -> Path:
    return venv_root / "Scripts" / "python.exe"


def _venv_pythonw(venv_root: Path) -> Path:
    return venv_root / "Scripts" / "pythonw.exe"


def ui_python_executable() -> Path:
    return _venv_python(ui_venv_dir())


def engine_python_executable() -> Path | None:
    path = _venv_python(active_engine_venv_dir())
    return path if path.is_file() else None


def _resolve_engine_python_exe() -> str:
    if use_split_engine_venv():
        eng = engine_python_executable()
        if eng is not None:
            return str(eng)
        ui = ui_python_executable()
        if ui.is_file():
            return str(ui)
    return sys.executable


def _prefer_pythonw_for_subprocess(exe: str) -> str:
    if sys.platform != "win32":
        return exe
    path = Path(exe)
    if path.name.lower() != "python.exe":
        return exe
    pyw = path.with_name("pythonw.exe")
    return str(pyw) if pyw.is_file() else exe


def read_ui_venv_home() -> Path | None:
    """``pyvenv.cfg`` ``home`` for the light UI ``.venv`` (uv managed runtime)."""
    cfg = ui_venv_dir() / "pyvenv.cfg"
    if not cfg.is_file():
        return None
    try:
        text = cfg.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("home = "):
            raw = line.split("=", 1)[1].strip()
            if raw:
                return Path(raw)
    return None


def uv_ui_shim_should_yield() -> bool:
    """True when this process is ``.venv\\Scripts\\pythonw`` and uv will run ``home\\pythonw``."""
    if not use_split_engine_venv():
        return False
    try:
        exe = Path(sys.executable).resolve()
    except OSError:
        return False
    ui = ui_venv_dir()
    shim_pyw = _venv_pythonw(ui).resolve()
    shim_py = _venv_python(ui).resolve()
    if exe not in (shim_pyw, shim_py):
        return False
    home = read_ui_venv_home()
    if home is None or not home.is_dir():
        return False
    try:
        home = home.resolve()
        root = install_root().resolve()
    except OSError:
        return False
    if not str(home).startswith(str(root)):
        return False
    return (home / "pythonw.exe").is_file()


def resolve_engine_python() -> str:
    """Engine venv ``python.exe`` (for ``uv --python``, paths)."""
    return _resolve_engine_python_exe()


def resolve_engine_subprocess_python() -> str:
    """Hidden child processes: probe, engine_server, model download."""
    return _prefer_pythonw_for_subprocess(_resolve_engine_python_exe())


def engine_subprocess_python_for_venv(venv_root: Path) -> str:
    """Probe/import python for a specific engine venv directory (e.g. fresh install slot)."""
    return _prefer_pythonw_for_subprocess(str(_venv_python(venv_root)))


def revert_active_engine_venv() -> bool:
    """Switch back to ``previous_engine_venv`` if its python exists (failed upgrade)."""
    if not use_split_engine_venv():
        return False
    manifest = read_runtime_manifest()
    prev = str(manifest.get("previous_engine_venv") or "").strip()
    if not prev:
        return False
    prev_dir = install_root() / prev
    if not _venv_python(prev_dir).is_file():
        return False
    write_runtime_manifest(active_slot=prev)
    return True


def engine_sync_subprocess_env() -> dict[str, str]:
    """Environment so ``uv sync`` targets the engine venv, not the light UI ``.venv``."""
    env = os.environ.copy()
    if use_split_engine_venv():
        venv = resolve_engine_venv_target()
        env["UV_PROJECT_ENVIRONMENT"] = str(venv)
        env["VIRTUAL_ENV"] = str(venv)
    return env


def ensure_engine_venv(uv: str, target: Path | None = None) -> Path:
    """Create engine venv directory if missing (installed layout only)."""
    root = project_root()
    venv_root = target or resolve_engine_venv_target()
    py = _venv_python(venv_root)
    if py.is_file():
        return py
    venv_root.parent.mkdir(parents=True, exist_ok=True)
    import subprocess

    from slysh.subprocess_win import subprocess_no_console_kwargs

    proc = subprocess.run(
        [uv, "venv", str(venv_root)],
        cwd=str(root),
        check=False,
        **subprocess_no_console_kwargs(),
    )
    if proc.returncode != 0 or not py.is_file():
        raise RuntimeError(f"Не удалось создать окружение engine: {venv_root}")
    return py


def write_runtime_manifest(
    *, active_slot: str | None = None, clear_previous: bool = False
) -> None:
    if not use_split_engine_venv():
        return
    from slysh.updates import uv_lock_fingerprint

    previous = read_runtime_manifest()
    slot = active_slot or str(previous.get("active_engine_venv") or "").strip()
    if not slot:
        target = resolve_engine_venv_target()
        slot = target.name
    prev_slot = previous.get("active_engine_venv")
    if clear_previous:
        next_previous = None
    elif active_slot and prev_slot and prev_slot != active_slot:
        next_previous = prev_slot
    else:
        next_previous = previous.get("previous_engine_venv")
    payload = {
        "ui_venv": UI_VENV_DIR,
        "engine_venv": ENGINE_VENV_DIR,
        "active_engine_venv": slot,
        "previous_engine_venv": next_previous,
        "lock_fingerprint": uv_lock_fingerprint(),
    }
    path = install_root() / RUNTIME_MANIFEST
    tmp = path.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def read_runtime_manifest() -> dict:
    path = install_root() / RUNTIME_MANIFEST
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def engine_venv_slot_names_to_keep(*, keep_previous: bool = False) -> set[str]:
    """Dirs under install root that must not be pruned (active, target, legacy, optionally previous)."""
    manifest = read_runtime_manifest()
    keep: set[str] = set()
    keys = ("active_engine_venv", "previous_engine_venv") if keep_previous else ("active_engine_venv",)
    for key in keys:
        name = str(manifest.get(key) or "").strip()
        if name:
            keep.add(name)
    keep.add(resolve_engine_venv_target().name)
    keep.add(ENGINE_VENV_DIR)
    return keep


def engine_slot_needs_resync() -> bool:
    """True when uv.lock fingerprint or target slot dir differs from active manifest (installed layout)."""
    if not use_split_engine_venv():
        return False
    from slysh.updates import uv_lock_fingerprint

    current_fp = uv_lock_fingerprint()
    if not current_fp:
        return False
    manifest = read_runtime_manifest()
    manifest_fp = str(manifest.get("lock_fingerprint") or "").strip()
    target_name = resolve_engine_venv_target().name
    active_name = str(manifest.get("active_engine_venv") or "").strip()
    if manifest_fp and manifest_fp != current_fp:
        return True
    if active_name and active_name != target_name:
        return True
    return False


def prune_stale_engine_venv_slots(*, keep_previous: bool = False) -> list[str]:
    """Delete old ``.venv-engine-<fp>`` dirs after a successful slot switch (installed layout).

    By default ``keep_previous=False`` also reclaims the superseded rollback slot (~8 GB)
    once the new slot has been verified and activated, and clears ``previous_engine_venv``
    in ``runtime-env.json``.
    """
    if not use_split_engine_venv():
        return []
    root = install_root()
    keep = engine_venv_slot_names_to_keep(keep_previous=keep_previous)
    removed: list[str] = []
    try:
        entries = list(root.iterdir())
    except OSError:
        logging.debug("could not list install root for engine prune", exc_info=True)
        return []
    for child in entries:
        if not child.is_dir() or not child.name.startswith(ENGINE_VENV_PREFIX):
            continue
        if child.name in keep:
            continue
        try:
            shutil.rmtree(child)
            removed.append(child.name)
            logging.info("pruned stale engine venv slot %s", child.name)
        except OSError:
            logging.warning("could not remove stale engine venv %s", child, exc_info=True)
    if not keep_previous:
        manifest = read_runtime_manifest()
        prev_name = str(manifest.get("previous_engine_venv") or "").strip()
        if prev_name and (prev_name in removed or not (root / prev_name).exists()):
            write_runtime_manifest(clear_previous=True)
    return removed


def prune_stale_engine_venv_slots_if_synced() -> list[str]:
    """Startup cleanup: reclaim leftover ``.venv-engine-*`` dirs when active slot matches current lock."""
    if not use_split_engine_venv():
        return []
    manifest = read_runtime_manifest()
    active_name = str(manifest.get("active_engine_venv") or "").strip()
    target_name = resolve_engine_venv_target().name
    if not active_name or active_name != target_name:
        return []
    if not _venv_python(install_root() / active_name).is_file():
        return []
    return prune_stale_engine_venv_slots(keep_previous=False)
