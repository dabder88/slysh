"""Wave E.7: engine venv slot name + manifest switch (installed layout)."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import slysh.runtime_env as runtime_env


def _fail(msg: str) -> int:
    print(f"smoke_runtime_env_slots: FAIL: {msg}", file=sys.stderr)
    return 1


def main() -> int:
    fp = "a" * 64
    home = Path(tempfile.mkdtemp(prefix="slysh-rt-"))
    with (
        patch.object(runtime_env, "install_root", return_value=home),
        patch.object(runtime_env, "use_split_engine_venv", return_value=True),
        patch("slysh.updates.uv_lock_fingerprint", return_value=fp),
    ):
        slot = runtime_env.engine_venv_dir_for_fingerprint(fp)
        if slot.name != ".venv-engine-" + ("a" * 16):
            return _fail(f"unexpected slot name {slot.name}")
        runtime_env.write_runtime_manifest(active_slot=slot.name)
        manifest_path = home / runtime_env.RUNTIME_MANIFEST
        if not manifest_path.is_file():
            return _fail("manifest not written")
        data = runtime_env.read_runtime_manifest()
        if data.get("active_engine_venv") != slot.name:
            return _fail(f"manifest active slot {data}")
        if data.get("lock_fingerprint") != fp:
            return _fail("manifest fingerprint")
        runtime_env.write_runtime_manifest(active_slot=".venv-engine-bbbbbbbbbbbbbbbb")
        data2 = runtime_env.read_runtime_manifest()
        if data2.get("previous_engine_venv") != slot.name:
            return _fail(f"expected previous slot, got {data2}")
        prev_scripts = home / slot.name / "Scripts"
        prev_scripts.mkdir(parents=True, exist_ok=True)
        (prev_scripts / "python.exe").write_bytes(b"")
        if not runtime_env.revert_active_engine_venv():
            return _fail("revert_active_engine_venv returned False")
        data3 = runtime_env.read_runtime_manifest()
        if data3.get("active_engine_venv") != slot.name:
            return _fail(f"revert did not restore active slot: {data3}")

        stale = home / ".venv-engine-deadbeefdeadbeef"
        stale.mkdir(parents=True)
        keep_other = home / ".venv-engine-bbbbbbbbbbbbbbbb"
        (keep_other / "Scripts").mkdir(parents=True, exist_ok=True)
        (keep_other / "Scripts" / "python.exe").write_bytes(b"")
        runtime_env.write_runtime_manifest(active_slot=keep_other.name)

        # With keep_previous=True, previous slot stays while unrelated stale slot is pruned.
        if slot.name not in runtime_env.engine_venv_slot_names_to_keep(keep_previous=True):
            return _fail("previous active slot should be kept when keep_previous=True")
        removed_keep_prev = runtime_env.prune_stale_engine_venv_slots(keep_previous=True)
        if stale.name not in removed_keep_prev:
            return _fail(f"expected stale slot pruned, removed={removed_keep_prev}")
        if stale.exists():
            return _fail("stale slot dir still exists")
        if not keep_other.is_dir():
            return _fail("kept slot was removed")

        # Default prune (after verified activation) reclaims superseded previous slot too.
        fp_b = "b" * 64
        with patch("slysh.updates.uv_lock_fingerprint", return_value=fp_b):
            removed_prev = runtime_env.prune_stale_engine_venv_slots()
            if slot.name not in removed_prev:
                return _fail(f"expected previous slot pruned, removed={removed_prev}")
            if slot.exists():
                return _fail("previous slot dir still exists after default prune")
            data4 = runtime_env.read_runtime_manifest()
            if data4.get("previous_engine_venv") is not None:
                return _fail(f"expected previous_engine_venv cleared, got {data4}")

    print("smoke_runtime_env_slots: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
