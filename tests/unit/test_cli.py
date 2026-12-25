from pathlib import Path

from manhwa_ocr.interfaces.cli.main import main


def test_cli_returns_input_error_code_for_missing_file(tmp_path: Path, capsys) -> None:
    exit_code = main(
        [
            "extract",
            "--input",
            str(tmp_path / "does_not_exist.webp"),
            "--lang",
            "korean",
            "--output",
            str(tmp_path / "out"),
        ]
    )
    captured = capsys.readouterr()
    assert exit_code == 2
    assert "does not exist" in captured.err
