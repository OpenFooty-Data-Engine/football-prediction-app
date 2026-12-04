from pathlib import Path


def test_openfooty_main_picker_mode_stops_before_provider_picker_and_collection():
    app = (Path(__file__).parents[1] / "app.py").read_text(encoding="utf-8")
    mode = app.index('openfooty_main_picker_mode = st.checkbox(')
    stop = app.index('if openfooty_main_picker_mode:', mode)
    stop_call = app.index('    st.stop()', stop)
    report_slot = app.index('report_download_slot = st.empty()', stop_call)
    provider_picker = app.index('client = None', report_slot)
    assert mode < stop < stop_call < report_slot < provider_picker
    assert "legacy provider-specific fixture picker" in app[stop:stop_call]


def test_main_picker_mode_is_opt_in_and_fails_closed_without_legacy_fallback():
    app = (Path(__file__).parents[1] / "app.py").read_text(encoding="utf-8")
    mode = app.index('openfooty_main_picker_mode = st.checkbox(')
    mode_end = app.index(")", mode)
    assert "value=False" in app[mode:mode_end]

    branch = app.index("if openfooty_main_picker_mode:", mode)
    stop_call = app.index("    st.stop()", branch)
    main_picker_branch = app[branch:stop_call + len("    st.stop()")]

    assert "legacy provider-specific fixture picker" in main_picker_branch
    assert "provider collection" in main_picker_branch
    assert "model execution" in main_picker_branch
    assert "ledger path" in main_picker_branch
    assert "st.stop()" in main_picker_branch

    forbidden_calls = (
        "APIFootballClient(",
        "SportmonksClient(",
        "collect_team_profile(",
        "collect_sportmonks_team_profile(",
        "predict_match(",
        "save_prediction_records(",
    )
    for call in forbidden_calls:
        assert call not in main_picker_branch
