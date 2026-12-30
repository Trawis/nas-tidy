import json
import os
import sys
import threading

import cli_ai
import llm
import pytest
from conftest import tree  # noqa: F401

STAND_IN = """
import json, os, sys, time
if "models" in sys.argv:
    print(json.dumps([{"model_id": "m1"}])); sys.exit()
text = sys.stdin.buffer.read().decode("utf-8")
json.dump({"args": sys.argv[1:], "text": text, "cwd": os.listdir(".")}, open(os.environ["STAND_IN_LOG"], "w"))
if "HANG" in text:
    time.sleep(60)
if "FAIL" in text:
    sys.exit("Error: No key found")
print(json.dumps({"items": [{"i": 1, "clean_name": "Reçu"}]}))
"""
SCHEMA = {"type": "object"}


@pytest.fixture()
def program(tmp_path, monkeypatch):
    (tmp_path / "llm.py").write_text(STAND_IN, "utf-8")
    if sys.platform == "win32":
        (tmp_path / "llm.cmd").write_text(f'@"{sys.executable}" "{tmp_path}\\llm.py" %*\n')
    else:
        exe = tmp_path / "llm"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{tmp_path}/llm.py" "$@"\n')
        exe.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("STAND_IN_LOG", str(tmp_path / "log.json"))
    monkeypatch.setenv("PYTHONUTF8", "1")
    return lambda: json.loads((tmp_path / "log.json").read_text("utf-8"))


def ask(text, **kw):
    return cli_ai.complete(
        "llm",
        "m1",
        [{"role": "system", "content": "Rules"}, {"role": "user", "content": text}],
        SCHEMA,
        **{"timeout": 20, **kw},
    )


def test_names_and_texts_are_input_and_never_arguments(program):
    nasty = 'reçu "$(touch x)" & del *.pdf --tool rm'
    assert json.loads(ask(nasty))["items"][0]["clean_name"] == "Reçu"
    got = program()
    assert nasty in got["text"] and "Rules" in got["text"] and got["cwd"] == []
    assert not any("touch" in a or "reçu" in a for a in got["args"])
    with pytest.raises(cli_ai.CliError):
        cli_ai.complete("llm", "x & calc", [], SCHEMA)


def test_a_nas_can_use_it_with_the_key_only(program):
    srv = cli_ai.make_server("llm", "right key", "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    cfg = {"url": f"http://127.0.0.1:{srv.server_port}", "model": "m1", "key": "right key", "timeout": 20}
    msgs = [{"role": "user", "content": "ç"}]
    try:
        assert llm.list_models(cfg["url"], "right key") == ["default", "m1"]
        assert llm.chat_json(cfg, msgs, SCHEMA)[0]["items"][0]["clean_name"] == "Reçu"
        for key in ("", "wrong"):
            with pytest.raises(llm.LLMError):
                llm.chat_json({**cfg, "key": key}, msgs, SCHEMA)
        with pytest.raises(llm.LLMError):
            llm.chat_json(cfg, [{"role": "user", "content": "FAIL"}], SCHEMA)
    finally:
        srv.shutdown()
        srv.server_close()
