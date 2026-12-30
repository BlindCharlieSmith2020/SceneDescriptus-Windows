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
