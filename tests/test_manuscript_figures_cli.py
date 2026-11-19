"""Real scripts/manuscript_figures.py check boundary for signed raster reviews.

The CLI must bind the same data_root the application gate uses so a real signed
visual review verifies instead of failing with visual_review_host_key_unavailable.
The private key lives only under the data_root password file; the drafting agent
never reads or injects it. The signed raster packet is reused verbatim from
``test_raster_method_review`` so this file only exercises the CLI boundary.
"""
import contextlib
import importlib.util
import io
import json
from pathlib import Path

import pytest

from test_manuscript_semantics import packet  # noqa: F401
from test_raster_method_review import KEY, raster_packet


def _import_cli():
    path = Path(__file__).resolve().parents[1] / "scripts" / "manuscript_figures.py"
    spec = importlib.util.spec_from_file_location("mfig_cli", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_packet(root, body, manifest, put):
    # Markdown must be written as raw UTF-8 bytes; put() json-dumps str values.
    (root / "manuscript/draft.md").write_bytes(body.encode())
    return put("manuscript/manifest.json", manifest)


def _data_root_with_key(tmp_path):
    data_root = tmp_path / "dataroot"
    control = data_root / "runtime/control"
    control.mkdir(parents=True)
    (control / "opencode-password").write_bytes(KEY + b"\n")
    return data_root


def test_cli_check_forwards_data_root_so_signed_review_verifies(packet, monkeypatch, tmp_path):
    root, reference, manifest, body, _review, put = raster_packet(packet)
    # The key exists ONLY under this data_root password file; the env var is unset.
    monkeypatch.delenv("PATHOREASON_VISUAL_REVIEW_KEY", raising=False)
    data_root = _data_root_with_key(tmp_path)
    manifest_ref = _write_packet(root, body, manifest, put)

    cli = _import_cli()
    monkeypatch.setattr(cli, "settings", lambda: {"data_root": str(data_root)})
    monkeypatch.setattr(cli, "workspace", lambda *a, **k: root)
    monkeypatch.setattr(cli, "contract_ref", lambda *a, **k: reference)

    class _Service:
        store = object()
    monkeypatch.setattr(cli, "Service", lambda: _Service())
    monkeypatch.setattr("sys.argv", ["manuscript_figures.py", "check", "--project", "prj_x",
                                     "--manuscript", "manuscript/draft.md",
                                     "--manifest", manifest_ref["path"]])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = cli.main()
    report = json.loads(out.getvalue())
    assert rc == 0, report
    assert report["status"] == "passed"
    assert report["figures"][0]["diagram_edges"] == 24


def test_cli_check_without_data_root_binding_would_fail(packet, monkeypatch, tmp_path):
    """Negatively pin the exact failure the fix removes.

    A real signed review checked without the data_root binding (the pre-fix CLI)
    cannot locate the host key and fails, which is why the CLI now forwards it.
    """
    root, reference, manifest, body, _review, _put = raster_packet(packet)
    monkeypatch.delenv("PATHOREASON_VISUAL_REVIEW_KEY", raising=False)
    _data_root_with_key(tmp_path)
    from pathoreason.manuscript_figures import check_figures
    with pytest.raises(ValueError, match="visual_review_host_key_unavailable"):
        check_figures(root, "manuscript/draft.md", body.encode(), manifest,
                      semantic_contract=reference, review_scope=None)
