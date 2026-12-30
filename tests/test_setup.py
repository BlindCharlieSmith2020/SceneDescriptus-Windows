from scene_descriptus import setup_helper


def test_parse_pull_line_percent():
    pct, status = setup_helper.parse_pull_line(
        '{"status":"downloading","completed":50,"total":200}')
    assert pct == 25
    assert status == "downloading"


def test_parse_pull_line_no_sizes():
    pct, status = setup_helper.parse_pull_line('{"status":"pulling manifest"}')
    assert pct is None
    assert status == "pulling manifest"
    assert setup_helper.parse_pull_line("not json") == (None, "")


def test_setup_summary_all_set():
    state = {"ffmpeg": True, "ollama_running": True,
             "ollama_installed": True, "model_ready": True, "models": []}
    assert setup_helper.setup_summary(state).startswith("All set")


def test_setup_summary_missing_bits_named():
    state = {"ffmpeg": False, "ollama_running": False,
             "ollama_installed": False, "model_ready": False, "models": []}
    text = setup_helper.setup_summary(state)
    assert "FFmpeg is missing" in text
    assert "Ollama is not running" in text
    assert "command" not in text.lower()


def test_resolve_model_names():
    from scene_descriptus.vision import resolve_model
    assert resolve_model(["qwen3-vl:4b"], "qwen3-vl:4b") == "qwen3-vl:4b"
    assert resolve_model(["moondream:latest"], "moondream") == "moondream:latest"
    assert resolve_model(["qwen3-vl:4b-instruct"], "qwen3-vl:4b")
    assert resolve_model(["llava:7b"], "qwen3-vl:4b") is None
    assert resolve_model([], "qwen3-vl:4b") is None
    assert resolve_model(None, "qwen3-vl:4b") is None


def test_check_model_missing_is_loud(monkeypatch):
    from scene_descriptus import vision
    monkeypatch.setattr(vision, "ollama_models",
                        lambda *a, **k: ["llava:7b"])
    try:
        vision.check_model("qwen3-vl:4b")
        assert False, "should raise"
    except vision.VisionError as exc:
        assert "not downloaded" in str(exc)
        assert "llava:7b" in str(exc)


def test_check_model_unreachable_is_loud(monkeypatch):
    from scene_descriptus import vision
    monkeypatch.setattr(vision, "ollama_models", lambda *a, **k: None)
    try:
        vision.check_model("qwen3-vl:4b")
        assert False
    except vision.VisionError as exc:
        assert "did not answer" in str(exc)
