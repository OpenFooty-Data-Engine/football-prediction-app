from pathlib import Path


def test_sportmonks_catalogue_sync_archives_reports_without_pushing_to_main():
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github" / "workflows" / "sportmonks-catalogue-sync.yml").read_text(encoding="utf-8")

    assert "contents: write" in workflow
    assert "pull-requests: write" in workflow
    assert "actions/upload-artifact@v4" in workflow
    assert "peter-evans/create-pull-request@v7" in workflow
    assert "reports/sportmonks_catalogue_sync/**" in workflow
    assert "retention-days: 90" in workflow
    assert "git push origin HEAD:main" not in workflow
    assert "git pull --rebase origin main" not in workflow


def test_sportmonks_catalogue_sync_preserves_incomplete_status_after_archiving():
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github" / "workflows" / "sportmonks-catalogue-sync.yml").read_text(encoding="utf-8")

    assert "id: sync" in workflow
    assert 'echo "exit_code=$exit_code" >> "$GITHUB_OUTPUT"' in workflow
    assert "Preserve incomplete catalogue status" in workflow
    assert "steps.sync.outputs.exit_code != '0'" in workflow
    assert "Review the report complete and errors fields before merging." in workflow
