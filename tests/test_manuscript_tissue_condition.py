"""First-pass tissue references must reach the provider as the first image."""
import base64
import hashlib
import importlib.util
import io
import json
from pathlib import Path

import pytest
from PIL import Image


@pytest.fixture
def generation(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / ".agents/skills/manuscript-to-latex/scripts/generate_method_figure.py"
    spec = importlib.util.spec_from_file_location("generate_method_figure", path)
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    for name, color in [("tissue.png", "pink"), ("style.png", "teal")]:
        Image.new("RGB", (3, 3), color).save(tmp_path / name)
    tissue = (tmp_path / "tissue.png").read_bytes()
    (tmp_path / "plan.md").write_text("example study")
    body = {"config": {"provider": "seedream", "model": "fixture", "api_key_env": "TEST_SEEDREAM_KEY"},
            "prompt": "Illustrate the workflow", "sources": ["plan.md"],
            "reference_images": ["tissue.png", "style.png"],
            "tissue_condition_sha256": hashlib.sha256(tissue).hexdigest()}
    monkeypatch.setenv("TEST_SEEDREAM_KEY", "fixture")
    requests = []

    class Transport:
        def open(self, req, timeout):
            requests.append(req.data)
            return io.BytesIO(json.dumps({"data": [{"b64_json": base64.b64encode(tissue).decode()}]}).encode())

    monkeypatch.setattr(adapter.urllib.request, "build_opener", lambda *_: Transport())

    def run():
        request = tmp_path / "request.json"
        request.write_text(json.dumps(body))
        return json.loads(adapter.generate(request, tmp_path / "out").read_bytes())

    return body, requests, run


def test_condition_binds_first_posted_image_and_original(generation, tmp_path):
    body, requests, run = generation
    receipt = run()
    posted, = requests
    images = json.loads(posted)["image"]
    assert [base64.b64decode(i.split(",")[1]) for i in images] == [
        (tmp_path / name).read_bytes() for name in body["reference_images"]]
    assert receipt["provider_payload_sha256"] == hashlib.sha256(posted).hexdigest()
    assert receipt["tissue_condition"] == {"field": "image", "index": 0, "sha256": body["tissue_condition_sha256"]}
    assert (tmp_path / "out/original.png").read_bytes() == (tmp_path / "tissue.png").read_bytes()


@pytest.mark.parametrize("error", ["missing", "reordered", "stale"])
def test_invalid_condition_prevents_dispatch(generation, tmp_path, error):
    body, requests, run = generation
    if error == "missing":
        body["sources"].append("tissue.png")
        body.pop("reference_images")
    elif error == "reordered":
        body["reference_images"].reverse()
    else:
        body["tissue_condition_sha256"] = "f" * 64
    with pytest.raises(ValueError, match="tissue_condition_first_image_mismatch"):
        run()
    assert not requests
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(("case", "reason"), [
    ("missing", "tissue_condition_requires_first_image"),
    ("stale", "tissue_condition_first_image_mismatch"),
    ("invalid", "invalid_tissue_condition_sha256"),
    ("canonical", "tissue_condition_not_supported_by_frozen_graph"),
])
def test_study_rejects_invalid_first_pass_before_allocating_output(tmp_path, monkeypatch, case, reason):
    from pathoreason import manuscript_semantics, service, study_io

    config = {"data_root": str(tmp_path)}
    monkeypatch.setattr(study_io, "workspace", lambda project, cfg: tmp_path)
    monkeypatch.setattr(study_io, "private_image_config", lambda cfg: {"model": "test", "api_key": "fixture"})
    def scoped_service(config):
        assert config["data_root"] == str(tmp_path)
        return object()
    monkeypatch.setattr(service, "Service", scoped_service)
    monkeypatch.setattr(manuscript_semantics, "contract_ref",
                        lambda svc, project: {"path": "canonical.json"} if case == "canonical" else None)
    source = tmp_path / "source"
    source.write_text("source")
    request = {"sources": ["source"], "reference_images": [] if case == "missing" else ["source"],
               "tissue_condition_sha256": "invalid" if case == "invalid" else "0" * 64}
    (tmp_path / "request.json").write_text(json.dumps(request))
    with pytest.raises(ValueError, match=reason):
        study_io.generate_image("prj_test", "request.json", "out", config)
    assert not (tmp_path / "out").exists()
