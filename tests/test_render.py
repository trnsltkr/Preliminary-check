from audit_agent.analyzer import AuditResult, Issue, Standard, parse_result
from audit_agent.render import render_html, render_text

SAMPLE = """Анализ завершён.
<result>
{
  "partial_read": false,
  "partial_note": "",
  "group_a": [
    {"location": "п. 1.2", "quote": "давленее 1,6 МПа", "problem": "опечатка",
     "variants": ["давление 1,6 МПа"], "rationale": "орфография",
     "standards": [], "also_wording": false}
  ],
  "group_b": [
    {"location": "Табл. 3", "quote": "DN 50 / 2\\"", "problem": "расхождение с чертежом",
     "variants": ["DN 50", "NPS 2"], "rationale": "единое обозначение",
     "standards": [
       {"code": "ГОСТ 28338-89", "title": "Проходы условные", "confirmed": true},
       {"code": "ISO 9999-99", "title": "сомнительный стандарт", "confirmed": false}
     ],
     "also_wording": true}
  ]
}
</result>"""


def test_parse_result():
    r = parse_result(SAMPLE)
    assert len(r.group_a) == 1 and len(r.group_b) == 1
    b = r.group_b[0]
    assert b.also_wording
    # номер неподтверждённого стандарта отбрасывается
    assert b.standards[1].code == "" and not b.standards[1].confirmed


def test_numbering_continues_into_group_b():
    html = render_html("Spec <1>.docx", "https://drive.google.com/x", parse_result(SAMPLE))
    assert '<ol start="1">' in html and '<ol start="2">' in html
    assert "Spec &lt;1&gt;.docx" in html
    assert "стандарт не подтверждён" in html
    assert "ISO 9999-99" not in html
    assert "связан также с формулировкой" in html


def test_empty_groups_and_partial_warning():
    r = AuditResult(partial_read=True, partial_note="Скан без текста.")
    html = render_html("a.pdf", "", r)
    assert html.count("Несоответствий не выявлено") == 2
    assert "прочитан не полностью" in html and "Скан без текста." in html
    text = render_text("a.pdf", "", r)
    assert "Б. Технические несоответствия" in text


def test_text_numbering():
    issue = Issue("п.1", "x", "y", ["z"], "r", [Standard("ГОСТ 1", "t", True)])
    text = render_text("f", "", AuditResult(group_a=[issue], group_b=[issue]))
    assert "1. Место в документе" in text and "2. Место в документе" in text
