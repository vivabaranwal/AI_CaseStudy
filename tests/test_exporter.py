from docx import Document

from backend.exporter import download_name, export, export_teaching_note


def text_of(path):
    return [p.text for p in Document(path).paragraphs]


def test_case_study_can_be_reopened(tmp_path):
    path = str(tmp_path / "case.docx")
    export("Tata & Sons <Ltd>\x00", "## BACKGROUND\nSales **grew**.\x07\n---\nRESULTS: Profit rose.\n\nREFERENCES\n1. A note",
           "apa7", path)
    lines = text_of(path)
    for expected in ("TATA & SONS <LTD>", "BACKGROUND", "Sales grew.", "RESULTS", "Profit rose.", "1. A note"):
        assert expected in lines


def test_teaching_note_can_be_reopened(tmp_path):
    path = str(tmp_path / "note.docx")
    export_teaching_note("Acme", "DISCUSSION QUESTIONS\n7. Why?\nANALYSIS\n- Point", "mla", path)
    lines = text_of(path)
    assert {"DISCUSSION QUESTIONS", "7. Why?", "ANALYSIS", "• Point"} <= set(lines)


def test_download_name_is_harmless():
    assert download_name("../../etc/passwd\r\n", "case_study.docx") == "etc_passwd_case_study.docx"
    assert download_name("टाटा", "case_study.docx") == "case_case_study.docx"
