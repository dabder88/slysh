from __future__ import annotations

from pathlib import Path

from slysh import runtime_env


def _mk_slot(root: Path, name: str) -> Path:
    slot = root / name
    scripts = slot / "Scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    (scripts / "python.exe").write_bytes(b"")
    return slot


def test_prune_removes_superseded_previous_slot_and_clears_manifest(monkeypatch, tmp_path: Path):
    old_fp = "a" * 64
    new_fp = "b" * 64
    old_slot = _mk_slot(tmp_path, ".venv-engine-" + "a" * 16)
    new_slot = _mk_slot(tmp_path, ".venv-engine-" + "b" * 16)
    stale_slot = _mk_slot(tmp_path, ".venv-engine-deadbeefdeadbeef")

    monkeypatch.setattr(runtime_env, "install_root", lambda: tmp_path)
    monkeypatch.setattr(runtime_env, "use_split_engine_venv", lambda: True)

    monkeypatch.setattr("slysh.updates.uv_lock_fingerprint", lambda: old_fp)
    runtime_env.write_runtime_manifest(active_slot=old_slot.name)

    monkeypatch.setattr("slysh.updates.uv_lock_fingerprint", lambda: new_fp)
    runtime_env.write_runtime_manifest(active_slot=new_slot.name)
    assert runtime_env.read_runtime_manifest()["previous_engine_venv"] == old_slot.name

    removed = runtime_env.prune_stale_engine_venv_slots()
    assert set(removed) == {old_slot.name, stale_slot.name}
    assert not old_slot.exists()
    assert not stale_slot.exists()
    assert new_slot.is_dir()
    assert runtime_env.read_runtime_manifest()["previous_engine_venv"] is None


def test_prune_if_synced_skips_when_active_differs_from_target(monkeypatch, tmp_path: Path):
    old_fp = "a" * 64
    new_fp = "b" * 64
    old_slot = _mk_slot(tmp_path, ".venv-engine-" + "a" * 16)
    extra_slot = _mk_slot(tmp_path, ".venv-engine-cccccccccccccccc")

    monkeypatch.setattr(runtime_env, "install_root", lambda: tmp_path)
    monkeypatch.setattr(runtime_env, "use_split_engine_venv", lambda: True)

    monkeypatch.setattr("slysh.updates.uv_lock_fingerprint", lambda: old_fp)
    runtime_env.write_runtime_manifest(active_slot=old_slot.name)

    # Lock changed to new_fp, active slot is still old_slot -> must NOT prune yet.
    monkeypatch.setattr("slysh.updates.uv_lock_fingerprint", lambda: new_fp)
    assert runtime_env.prune_stale_engine_venv_slots_if_synced() == []
    assert extra_slot.is_dir()

    # Once active matches target, startup cleanup reclaims leftover slots.
    new_slot = _mk_slot(tmp_path, ".venv-engine-" + "b" * 16)
    runtime_env.write_runtime_manifest(active_slot=new_slot.name)
    removed = runtime_env.prune_stale_engine_venv_slots_if_synced()
    assert set(removed) == {old_slot.name, extra_slot.name}
    assert not old_slot.exists()
    assert not extra_slot.exists()
    assert new_slot.is_dir()
