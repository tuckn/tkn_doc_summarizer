from __future__ import annotations

import json
from pathlib import Path

import pytest

import doc_summarizer.config as config_module
from doc_summarizer.cli import build_parser, config_lines
from doc_summarizer.cli import main as cli_main


def main(argv: list[str]) -> int:
    return cli_main(["--json", *argv])


def test_help_names_url_behavior(capsys: object) -> None:
    parser = build_parser()
    assert parser.prog == "tkn-doc-summarizer"
    assert "does not fetch web pages" in parser.description


def test_summarize_help_and_removed_synthesize(capsys: pytest.CaptureFixture[str]) -> None:
    parser = build_parser()
    assert "synthesize" not in parser.format_help()
    with pytest.raises(SystemExit) as help_exit:
        parser.parse_args(["summarize", "--help"])
    assert help_exit.value.code == 0
    help_text = capsys.readouterr().out
    for option in (
        "--mode", "--sources-file", "--comparison-profile", "--title",
        "--extend-sources", "--conversation-date", "--context",
    ):
        assert option in help_text
    with pytest.raises(SystemExit) as removed_exit:
        parser.parse_args(["synthesize", "one.md", "two.md"])
    assert removed_exit.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize(
    "inputs,message",
    [
        ([], "provide at least one SOURCE"),
        (["--mode", "compare"], "provide at least one SOURCE"),
        (["one.md", "--mode", "compare"], "at least two sources"),
        (["one.md", "--title", "Title"], "--title requires multiple sources"),
        (
            ["one.md", "--mode", "compare", "--conversation-date", "2026-10-17"],
            "--conversation-date requires --mode series",
        ),
    ],
)
def test_unified_cli_rejects_invalid_inputs_without_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], inputs: list[str], message: str,
) -> None:
    assert main([
        "summarize", *inputs, "--output-root", str(tmp_path / "out"),
        "--reports-root", str(tmp_path / "reports"), "--dry-run",
    ]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["status"] == "failed"
    assert message in captured.err
    assert not (tmp_path / "out").exists() and not (tmp_path / "reports").exists()


@pytest.mark.parametrize(
    "profile", ["default-ja", "default-en", "conversation-ja", "meeting-minutes-ja"],
)
@pytest.mark.parametrize("count", [1, 2])
def test_series_cli_shares_summary_profiles_for_single_and_multiple_inputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], profile: str, count: int,
) -> None:
    sources = [tmp_path / f"part-{index}.md" for index in range(count)]
    for source in sources:
        source.write_text("# Part\n\nContent.", encoding="utf-8")
    listing = tmp_path / "sources.txt"
    listing.write_text("\n".join(source.name for source in sources), encoding="utf-8")
    extra = (
        ["--conversation-date", "2026-10-17"]
        if profile in ("conversation-ja", "meeting-minutes-ja") else []
    )
    assert main([
        "summarize", "--sources-file", str(listing), "--summary-profile", profile,
        *extra, "--output-root", str(tmp_path / "out"),
        "--reports-root", str(tmp_path / "reports"), "--dry-run",
    ]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["details"]["summary_profile"] == profile
    assert payload["details"].get("source_count", 1) == count
    assert not (tmp_path / "out").exists() and not (tmp_path / "reports").exists()


def test_extend_sources_is_rejected_in_series_mode(capsys: object) -> None:
    assert main(["summarize", "--extend-sources", "--dry-run"]) == 1
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert "--extend-sources requires --mode compare" in captured.err
    assert json.loads(captured.out)["status"] == "failed"


def test_dry_run_outputs_only_json_to_stdout(
    tmp_path: Path,
    capsys: object,
) -> None:
    source = tmp_path / "source.md"
    source.write_text("# Title\n\nContent.", encoding="utf-8")
    code = main(
        [
            "summarize",
            str(source),
            "--output-root",
            str(tmp_path / "output"),
            "--dry-run",
        ]
    )
    assert code == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(captured.out)
    assert payload["status"] == "planned"
    assert "[INFO]" in captured.err
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("mode", ["summary", "series", "compare"])
def test_cli_accepts_repeated_context_text_and_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mode: str
) -> None:
    from doc_summarizer.context import context_sha256

    first, second = tmp_path / "one.md", tmp_path / "two.md"
    first.write_text("# One\n\nFirst.", encoding="utf-8")
    second.write_text("# Two\n\nSecond.", encoding="utf-8")
    context = tmp_path / "background.md"
    context.write_text("Reference text.", encoding="utf-8")
    args = (
        ["summarize", str(first)]
        if mode == "summary" else ["summarize", str(first), str(second)]
    )
    if mode == "compare":
        args.extend(["--mode", "compare", "--comparison-profile", "claims-ja"])
    args.extend([
        "--context", str(context), "--context", "Meeting hint.", "--context", str(context),
        "--output-root", str(tmp_path / "out"), "--reports-root", str(tmp_path / "reports"),
        "--dry-run",
    ])
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["details"]["context_sha256"] == context_sha256(
        "Reference text.\n\nMeeting hint.\n\nReference text."
    )
    assert not (tmp_path / "out").exists() and not (tmp_path / "reports").exists()


def test_cli_rejects_missing_context_file_without_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "one.md"
    source.write_text("# One\n\nFirst.", encoding="utf-8")
    assert main([
        "summarize", str(source), "--context", str(tmp_path / "missing.md"),
        "--output-root", str(tmp_path / "out"), "--reports-root", str(tmp_path / "reports"),
    ]) == 1
    assert "cannot read --context file" in capsys.readouterr().err
    assert not (tmp_path / "out").exists() and not (tmp_path / "reports").exists()


def test_context_help_exposes_only_repeatable_unified_option(
    capsys: pytest.CaptureFixture[str],
) -> None:
    parser = build_parser()
    args = parser.parse_args(
        ["summarize", "source.md", "--context", "first", "--context", "second"]
    )
    assert args.context == ["first", "second"]
    with pytest.raises(SystemExit) as error:
        parser.parse_args(["summarize", "source.md", "--context-file", "context.md"])
    assert error.value.code == 2
    assert "unrecognized arguments: --context-file" in capsys.readouterr().err

def test_series_dry_run_outputs_resolved_sources_without_writes(
    tmp_path: Path,
    capsys: object,
) -> None:
    first = tmp_path / "one.md"
    second = tmp_path / "two.md"
    first.write_text("# One\n\nFirst.", encoding="utf-8")
    second.write_text("# Two\n\nSecond.", encoding="utf-8")

    code = main(
        [
            "summarize",
            str(first),
            str(second),
            "--title",
            "Complete article",
            "--output-root",
            str(tmp_path / "output"),
            "--dry-run",
        ]
    )

    assert code == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(captured.out)
    assert payload["status"] == "planned"
    assert payload["details"]["synthesis_mode"] == "series"
    assert payload["details"]["source_count"] == 2
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("from_list", [False, True])
def test_series_accepts_one_cli_source(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], from_list: bool
) -> None:
    source = tmp_path / "one.md"
    source.write_text("# One\n\nFirst.", encoding="utf-8")

    listing = tmp_path / "sources.txt"
    listing.write_text("one.md\n", encoding="utf-8")
    inputs = ["--sources-file", str(listing)] if from_list else [str(source)]
    code = main([
        "summarize", *inputs, "--mode", "series",
        "--output-root", str(tmp_path / "output"), "--dry-run",
    ])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["source_path"] == str(source)
    assert "synthesis_mode" not in payload["details"]
    assert not (tmp_path / "output").exists()


def test_compare_dry_run_reports_compare_profile(tmp_path: Path, capsys: object) -> None:
    first = tmp_path / "one.md"
    second = tmp_path / "two.md"
    first.write_text("# One\n\nShared idea.", encoding="utf-8")
    second.write_text("# Two\n\nDifferent view.", encoding="utf-8")

    code = main(
        [
            "summarize",
            str(first),
            str(second),
            "--mode",
            "compare",
            "--title",
            "Article comparison",
            "--output-root",
            str(tmp_path / "output"),
            "--dry-run",
        ]
    )

    assert code == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(captured.out)
    assert payload["details"]["synthesis_mode"] == "compare"
    assert payload["details"]["summary_profile"] == "compare-ja"
    assert not (tmp_path / "output").exists()


def test_claims_list_dry_run_uses_selected_profile_without_writes(
    tmp_path: Path, capsys: object,
) -> None:
    (tmp_path / "one.md").write_text("# One\n\nShared idea.", encoding="utf-8")
    (tmp_path / "two.md").write_text("# Two\n\nAnother claim.", encoding="utf-8")
    listing = tmp_path / "sources.txt"
    listing.write_text("one.md\ntwo.md\n", encoding="utf-8")
    before = sorted(tmp_path.rglob("*"))
    code = main([
        "summarize", "--sources-file", str(listing), "--mode", "compare",
        "--comparison-profile", "claims-ja", "--output-root", str(tmp_path / "output"),
        "--reports-root", str(tmp_path / "reports"), "--dry-run",
    ])
    assert code == 0
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(captured.out)
    assert payload["details"]["summary_profile"] == "claims-ja"
    assert payload["details"]["source_paths"] == [
        str(tmp_path / "one.md"), str(tmp_path / "two.md")
    ]
    assert sorted(tmp_path.rglob("*")) == before


@pytest.mark.parametrize("extra", [["one.md"], ["--comparison-profile", "claims-ja"]])
def test_rejects_ambiguous_list_or_profile_in_series(
    tmp_path: Path, capsys: object, extra: list[str],
) -> None:
    listing = tmp_path / "sources.txt"
    listing.write_text("one.md\ntwo.md\n", encoding="utf-8")
    code = main(["summarize", "--sources-file", str(listing), "--dry-run", *extra])
    assert code == 1
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert json.loads(captured.out)["status"] == "failed"


def test_list_duplicate_aliases_are_rejected(tmp_path: Path, capsys: object) -> None:
    (tmp_path / "one.md").write_text("# One\n\nClaim.", encoding="utf-8")
    listing = tmp_path / "sources.txt"
    listing.write_text("one.md\n./one.md\n", encoding="utf-8")
    code = main(["summarize", "--sources-file", str(listing), "--dry-run"])
    assert code == 1
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert "same local source" in captured.err


def test_validate_invalid_note_returns_nonzero(
    tmp_path: Path,
    capsys: object,
) -> None:
    path = tmp_path / "invalid.md"
    path.write_text("# Not generated", encoding="utf-8")
    assert main(["validate", str(path)]) == 1
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert json.loads(captured.out)["valid"] is False
    assert "[ERROR]" in captured.err


def test_quiet_and_verbose_are_mutually_exclusive() -> None:
    parser = build_parser()
    try:
        parser.parse_args(["summarize", "a.md", "--quiet", "--verbose"])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("mutually exclusive arguments were accepted")


def test_config_list_json_reports_summary_profile_resources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: object,
) -> None:
    monkeypatch.setattr(
        config_module,
        "global_config_path",
        lambda: tmp_path / "missing-config.yaml",
    )

    assert main(["config", "list", "--json"]) == 0

    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    profile = payload["values"]["summary_profile"]
    assert profile["name"] == "default-ja"
    assert profile["source"] == "package:profiles/summary/default-ja"
    assert profile["output_schema"]["source"].endswith("output.schema.json")
    assert profile["template"]["source"].endswith("template.md")
    comparison = payload["values"]["comparison_profile"]
    assert comparison["name"] == "compare-ja"
    assert comparison["source"] == "package:profiles/comparison/compare-ja"
    assert payload["values"]["source_path_format"] == "native"
    assert payload["value_sources"]["source_path_format"] == "built-in defaults"


def test_config_init_reports_created_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: object,
) -> None:
    target = tmp_path / "user" / "config.yaml"
    monkeypatch.setattr(config_module, "global_config_path", lambda: target)

    assert main(["config", "init"]) == 0

    captured = capsys.readouterr()  # type: ignore[attr-defined]
    payload = json.loads(captured.out)
    assert payload == {
        "status": "created",
        "path": str(target),
        "backup_path": None,
    }
    assert "[SUCCESS]" in captured.err


def test_config_init_refuses_to_replace_edited_file_without_force(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: object,
) -> None:
    target = tmp_path / "config.yaml"
    target.write_text("model: custom\n", encoding="utf-8")
    monkeypatch.setattr(config_module, "global_config_path", lambda: target)

    assert main(["config", "init"]) == 1

    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert json.loads(captured.out)["status"] == "failed"
    assert "re-run with --force" in captured.err
    assert target.read_text(encoding="utf-8") == "model: custom\n"


def test_config_list_json_accepts_cli_summary_profile_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: object,
) -> None:
    monkeypatch.setattr(
        config_module,
        "global_config_path",
        lambda: tmp_path / "missing-config.yaml",
    )

    assert main(["config", "list", "--json", "--summary-profile", "default-en"]) == 0

    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["values"]["summary_profile"]["name"] == "default-en"
    assert (
        payload["value_sources"]["generation.summary.profiles.default.summary_profile"]
        == "CLI options"
    )


@pytest.mark.parametrize("json_output", [False, True])
def test_config_list_is_read_only_and_reports_winning_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    json_output: bool,
) -> None:
    import subprocess

    import doc_summarizer.providers.bridge as bridge_module

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config_module, "user_root", lambda: tmp_path / "user")
    global_config = tmp_path / "global.yaml"
    global_config.write_text("max_input_bytes: 100\n", encoding="utf-8")
    monkeypatch.setattr(config_module, "global_config_path", lambda: global_config)
    local_config = tmp_path / ".tkn" / "doc_summarizer" / "config.yaml"
    local_config.parent.mkdir(parents=True)
    local_config.write_text("max_input_bytes: 200\n", encoding="utf-8")
    explicit_config = tmp_path / "explicit.yaml"
    explicit_config.write_text("max_input_bytes: 300\n", encoding="utf-8")
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}

    def unexpected_execution(*args: object, **kwargs: object) -> None:
        raise AssertionError("Configuration listing must not execute a provider or subprocess")

    monkeypatch.setattr(bridge_module.Runtime, "generate", unexpected_execution)
    monkeypatch.setattr(subprocess, "Popen", unexpected_execution)
    args = [
        "config",
        "list",
        "--config",
        str(explicit_config),
        "--max-input-bytes",
        "400",
        "--summary-profile",
        "default-en",
    ]
    if json_output:
        args.append("--json")
    assert cli_main(args) == 0
    captured = capsys.readouterr()
    assert captured.err == "[INFO] Showing resolved configuration\n"
    assert "\x1b" not in captured.out
    if json_output:
        payload = json.loads(captured.out)
        assert payload["sources"] == [
            "built-in defaults",
            str(global_config),
            str(local_config),
            str(explicit_config),
            "CLI options",
        ]
        assert payload["values"]["max_input_bytes"] == 400
        assert payload["value_sources"]["max_input_bytes"] == "CLI options"
        assert payload["generationResolved"]["summary"]["will_call_provider"] is False
        assert payload["generationResolved"]["comparison"]["will_call_provider"] is False
    else:
        lines = captured.out.splitlines()
        assert all("=" in line for line in lines)
        assert f"sources[3]={explicit_config}" in lines
        assert "values.max_input_bytes=400" in lines
        assert "value_sources.max_input_bytes=CLI options" in lines
        assert "values.summary_profile.name=default-en" in lines
        assert "values.source_roots=[]" in lines
        assert "values.generation.summary.profiles.default.overrides={}" in lines
        assert "generationResolved.summary.will_call_provider=false" in lines
        assert "generationResolved.comparison.will_call_provider=false" in lines
    after = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    assert after == before
    assert not (tmp_path / "user").exists()


def test_config_lines_preserve_paths_and_single_line_values() -> None:
    assert config_lines(
        {
            "path": r"C:\Users\ExampleUser\Documents",
            "nested": {"items": [{"active": True}, False, None, 42, 1.5]},
            "empty_list": [],
            "empty_mapping": {},
            "text": "日本語=値\r\n\t\x1b",
        }
    ) == [
        r"path=C:\Users\ExampleUser\Documents",
        "nested.items[0].active=true",
        "nested.items[1]=false",
        "nested.items[2]=null",
        "nested.items[3]=42",
        "nested.items[4]=1.5",
        "empty_list=[]",
        "empty_mapping={}",
        r"text=日本語=値\r\n\t\u001b",
    ]


@pytest.mark.parametrize("extra", [[], ["--json"]])
def test_config_list_quiet_suppresses_only_logs(
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
) -> None:
    assert main(["config", "list", "--quiet", *extra]) == 0
    captured = capsys.readouterr()
    assert captured.out and captured.err == ""


def test_config_list_help_and_removed_show(capsys: pytest.CaptureFixture[str]) -> None:
    parser = build_parser()
    with pytest.raises(SystemExit) as help_exit:
        parser.parse_args(["config", "list", "--help"])
    assert help_exit.value.code == 0
    help_text = capsys.readouterr().out
    assert "--json" in help_text and "key=value" in help_text
    with pytest.raises(SystemExit) as old_exit:
        parser.parse_args(["config", "show"])
    assert old_exit.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize("extra", [[], ["--json"]])
def test_config_list_missing_explicit_config_returns_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
) -> None:
    assert main(["config", "list", "--config", str(tmp_path / "absent.yaml"), *extra]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["status"] == "failed"
    assert "[ERROR]" in captured.err and "does not exist" in captured.err


@pytest.mark.parametrize(
    "mode,count,expected",
    [("series", 1, "default-en"), ("series", 2, "default-en"), ("compare", 2, "claims-ja")],
)
def test_generation_group_routes_connection_and_format_together(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mode: str, count: int, expected: str,
) -> None:
    import yaml

    config = tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump({"generation": {
        kind: {
            "default_profile": "work",
            "profiles": {"work": {
                "genai_profile": "codex-default",
                f"{kind}_profile": "default-en" if kind == "summary" else "claims-ja",
                "overrides": {"model": f"{kind}-model", "timeout_seconds": 71},
            }},
        } for kind in ("summary", "comparison")
    }}), encoding="utf-8")
    sources = [tmp_path / f"part-{index}.md" for index in range(count)]
    for source in sources:
        source.write_text("# Part\n\nContent.", encoding="utf-8")
    assert main([
        "summarize", *map(str, sources), "--mode", mode, "--config", str(config),
        "--output-root", str(tmp_path / "out"), "--reports-root", str(tmp_path / "reports"),
        "--dry-run",
    ]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["details"]["summary_profile"] == expected
    plan = result["details"]["bridge_plan"]
    assert plan["model"] == ("comparison-model" if mode == "compare" else "summary-model")
    assert plan["timeout_seconds"] == 71
    assert not (tmp_path / "out").exists() and not (tmp_path / "reports").exists()


def test_config_list_overrides_comparison_without_changing_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    config = tmp_path / "config.yaml"
    config.write_text(
        "generation:\n  summary:\n    profiles:\n      default:\n"
        "        summary_profile: conversation-ja\n  comparison:\n    profiles:\n"
        "      work:\n        genai_profile: codex-default\n"
        "        comparison_profile: claims-ja\n",
        encoding="utf-8",
    )
    assert main([
        "config", "list", "--config", str(config), "--mode", "compare", "--profile", "work",
        "--model", "comparison-model", "--comparison-profile", "compare-en", "--json",
    ]) == 0
    payload = json.loads(capsys.readouterr().out)
    resolved = payload["generationResolved"]
    assert resolved["summary"]["summary_profile"] == "conversation-ja"
    assert resolved["summary"]["default_profile"] == "default"
    assert resolved["summary"]["model"] is None
    assert resolved["comparison"]["comparison_profile"] == "compare-en"
    assert resolved["comparison"]["default_profile"] == "work"
    assert resolved["comparison"]["model"] == "comparison-model"
    assert payload["values"]["comparison_profile"]["name"] == "compare-en"
    assert (
        payload["value_sources"]["generation.comparison.profiles.work.overrides.model"]
        == "CLI options"
    )


@pytest.mark.parametrize(
    "extra,message",
    [
        (["--summary-profile", "default-en"], "--summary-profile requires --mode series"),
        (["--summary-prompt", "custom.md"], "--summary-prompt is not supported"),
    ],
)
def test_compare_rejects_summary_specific_overrides(
    capsys: pytest.CaptureFixture[str], extra: list[str], message: str,
) -> None:
    assert main(["summarize", "one.md", "two.md", "--mode", "compare", *extra]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["status"] == "failed" and message in captured.err


@pytest.mark.parametrize("option", ["--codex-executable", "--codex-timeout-seconds"])
def test_removed_legacy_cli_options_are_rejected(
    capsys: pytest.CaptureFixture[str], option: str,
) -> None:
    with pytest.raises(SystemExit) as error:
        build_parser().parse_args(["summarize", "one.md", option, "60"])
    assert error.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


@pytest.mark.parametrize("mode,count", [("series", 1), ("series", 2), ("compare", 2)])
def test_app_genai_profiles_select_connection_without_bridge_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mode: str, count: int,
) -> None:
    import yaml

    app_path = tmp_path / "config.yaml"
    app_path.write_text(yaml.safe_dump({
        "schema_version": "3.0.0",
        "genai_profiles": {
            "first": {"provider": "github-copilot"},
            "second": {"provider": "claude-code", "model": "second-model"},
        },
        "generation": {
            kind: {"profiles": {"default": {"genai_profile": "first"}}}
            for kind in ("summary", "comparison")
        },
    }), encoding="utf-8")
    sources = [tmp_path / f"part-{index}.md" for index in range(count)]
    for source in sources:
        source.write_text("# Part\n\nContent.", encoding="utf-8")
    args = [
        "summarize", *map(str, sources), "--mode", mode, "--config", str(app_path),
        "--output-root", str(tmp_path / "out"), "--reports-root", str(tmp_path / "reports"),
        "--dry-run", "--json",
    ]
    for extra, name, provider in (
        ([], "first", "github-copilot"),
        (["--genai-profile", "second"], "second", "claude-code"),
        (["--genai-profile", "codex-default"], "codex-default", "codex"),
    ):
        assert main([*args, *extra]) == 0
        plan = json.loads(capsys.readouterr().out)["details"]["bridge_plan"]
        assert plan["profile_name"] == name
        assert plan["provider"] == provider
        assert plan["will_call_provider"] is False
    assert main([*args, "--genai-profile", "shared-only"]) != 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["status"] == "failed"
    assert "not defined in genai_profiles: shared-only" in captured.err
    assert main(["config", "list", "--config", str(app_path), "--json"]) == 0
    listing = json.loads(capsys.readouterr().out)
    assert listing["values"]["genai_profiles"]["second"]["model"] == "second-model"
    assert listing["value_sources"]["genai_profiles.first.provider"] == str(app_path)
    for kind in ("summary", "comparison"):
        assert listing["values"]["generation"][kind]["profiles"]["default"]["genai_profile"] == (
            "first"
        )
        assert listing["generationResolved"][kind]["profile_name"] == "first"
        assert listing["generationResolved"][kind]["provider"] == "github-copilot"
    assert not (tmp_path / "out").exists() and not (tmp_path / "reports").exists()


def test_removed_bridge_profile_option_is_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as error:
        build_parser().parse_args(["summarize", "one.md", "--bridge-profile", "codex-default"])
    assert error.value.code == 2
    assert "--bridge-profile was replaced by --genai-profile" in capsys.readouterr().err
