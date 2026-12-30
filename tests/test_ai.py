import ai
import core
import pytest
from conftest import D, scan, tree, write  # noqa: F401

CODES = {"12.03", "13.01"}


def _f(stem, ext="pdf"):
    return {"stem": stem, "ext": ext}


def test_hostile_reply_is_neutralized():
    batch = [_f("Reçu 2023")]
    reply = {
        "items": [
            {
                "i": 1,
                "jd_id": "../../etc",
                "clean_name": "../../outside/evil",
                "confidence": 7,
                "description": "x" * 5000,
                "doc_type": "rm -rf",
                "language": "klingon",
            },
            {"i": 99, "jd_id": "12.03"},
            {"i": 1, "jd_id": "12.03"},
            "garbage",
        ]
    }
    out = ai.validate_reply(reply, batch, CODES)
    v = out[1]
    assert list(out) == [1]
    assert v["jd_id"] == "" and v["clean_name"] is None
    assert v["confidence"] == 0.07 and len(v["description"]) == 200
    assert v["doc_type"] == "other" and v["language"] == "other"


@pytest.mark.parametrize(
    "stem, proposed, want, problem",
    [
        ("recu_2023 (1)", "2023 recu", "2023 recu", None),
        ("Счет за воду", "Schet za vodu", None, "Cyrillic to Latin"),
        ("Dogovor", "Договор", None, "Latin to Cyrillic"),
        ("Reçu de loyer", "Recu de loyer", None, "accents"),
        ("Reçu", "Reçu", None, None),
        ("picture", "recu\u202egpj", "recugpj", None),
        ("Reçu", "Reçu.pdf", None, None),
        ("scan", 'a:b*c?"d', "a-b-c--d", None),
    ],
)
def test_check_name(stem, proposed, want, problem):
    name, why = ai.check_name(proposed, stem, "pdf")
    assert name == want
    assert (problem is None and why is None) or problem in why


def test_api_key_is_not_sent_to_a_new_server(tree):
    ai.save_settings({"llm_url": "http://10.0.0.5:11434", "llm_api_key": "sk-secret"})
    ai.save_settings({"llm_model": "x"})
    assert core.get_setting("llm_api_key") == "sk-secret"
    ai.save_settings({"llm_url": "http://evil.example:11434"})
    assert core.get_setting("llm_api_key") == ""
