import ast
import hashlib
import json
import pytest
from types import SimpleNamespace
from pathlib import Path

from dti_ui_v1.services.legacy_runtime import (
    PUBLIC_CLASS_ENDPOINT,
    vanilla_request,
    vanilla_response,
)
from dti_ui_v1.services import run_store


ROOT = Path(__file__).resolve().parents[1]


def test_apply_text_updates_both_widget_namespaces_before_rerender():
    tree = ast.parse((ROOT / "app.py").read_text())
    sync = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "sync_form_from_text")
    state = {"paper_text": "stale", "paper_text_widget": "edited",
             "dti_ui_candidate_H0": 72.9, "dti_ui_candidate_f_EDE": 0.082}
    profiles = {"TARGET_MODEL": {"H0": 68.4, "f_EDE": 0.0162, "z_c": 3200},
                "LCDM": {"H0": 67.0}}
    namespace = {"st": SimpleNamespace(session_state=state),
                 "np": SimpleNamespace(nan=float("nan"), isnan=lambda v: v != v),
                 "parse_blocks": lambda text: profiles if text == "edited" else {},
                 "first_block_dict": lambda data, key: data.get(key, {}),
                 "_DTI_UI_PARAM_ORDER_V1": ["H0", "f_EDE"]}
    exec(compile(ast.Module(body=[sync], type_ignores=[]), "app.py", "exec"), namespace)
    namespace["sync_form_from_text"]()
    assert state["paper_text"] == "edited"
    assert state["target_H0"] == state["dti_ui_candidate_H0"] == 68.4
    assert state["target_f_EDE"] == state["dti_ui_candidate_f_EDE"] == 0.0162
    assert state["target_z_c"] == 3200
    assert state["lcdm_H0"] == state["dti_ui_reference_H0"] == 67.0
    button = next(n for n in ast.walk(tree) if isinstance(n, ast.Call)
                  and any(k.arg == "key" and isinstance(k.value, ast.Constant)
                          and k.value.value == "sidebar_text_to_form_v606" for k in n.keywords))
    assert any(k.arg == "on_click" and isinstance(k.value, ast.Name)
               and k.value.id == "sync_form_from_text" for k in button.keywords)


def test_public_probe_preserves_amplitude_and_selects_vanilla():
    original = {"H0": 71.0, "ln1010A_s": 3.12}
    request = vanilla_request(PUBLIC_CLASS_ENDPOINT, original)
    assert request == {"H0": 71.0, "ln10_10_As": 3.12, "f_EDE": 0.0}
    assert original == {"H0": 71.0, "ln1010A_s": 3.12}
    local = "http://127.0.0.1:8011/axiclass/live-vanilla-probe"
    assert vanilla_request(local, original) == original


def test_public_probe_response_supports_existing_renderer():
    body = {"status": "ok", "derived": {"sigma8_CLASS": 0.81, "S8_CLASS": 0.83}}
    response = vanilla_response(PUBLIC_CLASS_ENDPOINT, body)
    assert response["ok"] is True
    assert response["derived_parameters"] == {"sigma8": 0.81, "S8": 0.83}
    assert vanilla_response(PUBLIC_CLASS_ENDPOINT, {"status": "failed"})["ok"] is False


def test_artifact_hash_and_r2_uploads(tmp_path, monkeypatch):
    monkeypatch.setenv("DTI_RUN_ARTIFACT_DIR", str(tmp_path))
    monkeypatch.setenv("DTI_EXTERNAL_STORAGE_BACKEND", "r2")
    for key in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"):
        monkeypatch.setenv(key, "test-only")
    monkeypatch.setattr(run_store, "_runtime_identity", lambda: {"python": "test"})
    monkeypatch.setattr(run_store, "_r2_get_json", lambda *args, **kwargs: None)
    uploaded = {}

    def put(key, payload, **kwargs):
        uploaded[key] = payload
        return {"uploaded": True, "key": key}

    monkeypatch.setattr(run_store, "_r2_put_json", put)
    result = run_store.save_run_artifact(
        route="class/compute", request={"H0": 71.0}, response={"status": "ok"}
    )
    artifact = json.loads(Path(result["path"]).read_text())
    digest = artifact.pop("artifact_sha256")
    canonical = json.dumps(artifact, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    assert hashlib.sha256(canonical).hexdigest() == digest
    assert len(uploaded) == 3
    assert result["external_storage"]["error"] is None
    saved = json.loads(Path(result["path"]).read_text())
    monkeypatch.setattr(run_store, "load_external_run_artifact", lambda key: saved)
    verified = run_store.verify_external_run_artifact("test/artifact.json", saved["run_id"], digest)
    assert verified["verified"] is True
    with pytest.raises(ValueError, match="run_id_mismatch"):
        run_store.verify_external_run_artifact("test/artifact.json", "wrong-run", digest)
    saved["request"]["H0"] = 73.0
    with pytest.raises(ValueError, match="sha256_mismatch"):
        run_store.verify_external_run_artifact("test/artifact.json", saved["run_id"], digest)


def test_sandbox_is_single_fragment_and_health_route_exists():
    source = (ROOT / "app.py").read_text()
    tree = ast.parse(source)
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                    and node.name == "_dti_render_external_class_sandbox")
    assert ast.unparse(function.decorator_list[0]) == "st.fragment"
    assert source.count('st.header("9. External CLASS API sandbox")') == 1
    assert source.count("_dti_render_external_class_sandbox()") == 2
    assert '"/dti/capability-status"' not in source
    assert 'f"{base}/axiclass/status"' not in source
    assert 'init_globals={"DTI_EMBEDDED_VIEW": True}' in source


def test_target_fede_display_preserves_four_decimal_places():
    tree = ast.parse((ROOT / "app.py").read_text())
    inputs = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
              and isinstance(node.func, ast.Attribute) and node.func.attr == "number_input"
              and any(keyword.arg == "key" and isinstance(keyword.value, ast.Constant)
                      and keyword.value.value == "target_f_EDE" for keyword in node.keywords)]
    assert len(inputs) == 1
    options = {keyword.arg: ast.literal_eval(keyword.value) for keyword in inputs[0].keywords}
    assert options["format"] == "%.4f"
    assert options["format"] % 0.082 == "0.0820"
    assert options["format"] % 0.0162 == "0.0162"
