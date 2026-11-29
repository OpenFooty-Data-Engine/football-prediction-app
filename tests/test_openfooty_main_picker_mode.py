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
