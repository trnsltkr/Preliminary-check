"""Оформление результата аудита в письмо: HTML для Gmail и текстовая версия."""

from __future__ import annotations

from html import escape

from .analyzer import AuditResult, Issue

GROUP_A_TITLE = "А. Лингвистические несоответствия"
GROUP_B_TITLE = "Б. Технические несоответствия"
NO_ISSUES = "Несоответствий не выявлено"
PARTIAL_WARNING = "Внимание: документ прочитан не полностью, часть содержимого могла быть недоступна."


def _standards_text(issue: Issue) -> list[str]:
    lines = []
    for s in issue.standards:
        if s.confirmed and s.code:
            lines.append(f"{s.code} — {s.title}" if s.title else s.code)
        else:
            lines.append(f"{s.title} — стандарт не подтверждён" if s.title else "стандарт не подтверждён")
    return lines


def _problem_text(issue: Issue) -> str:
    text = issue.problem
    if issue.also_wording:
        text += " (пункт связан также с формулировкой)"
    return text


def _issue_html(issue: Issue) -> str:
    parts = [f"<b>Место в документе:</b> {escape(issue.location or '—')}<br>"]
    problem = escape(_problem_text(issue))
    if issue.quote:
        problem = f"«<i>{escape(issue.quote)}</i>» — {problem}"
    parts.append(f"<b>Проблема:</b> {problem}<br>")
    parts.append("<b>Варианты решения/перевода:</b>")
    if issue.variants:
        parts.append("<ul>" + "".join(f"<li>{escape(v)}</li>" for v in issue.variants) + "</ul>")
    else:
        parts.append(" —<br>")
    parts.append(f"<b>Обоснование и стандарты:</b> {escape(issue.rationale or '—')}")
    standards = _standards_text(issue)
    if standards:
        parts.append("<ul>" + "".join(f"<li>{escape(s)}</li>" for s in standards) + "</ul>")
    return "<li>" + "".join(parts) + "</li>"


def _group_html(title: str, issues: list[Issue], start: int) -> str:
    html = f"<h3>{escape(title)}</h3>"
    if not issues:
        return html + f"<p>{NO_ISSUES}.</p>"
    return html + f'<ol start="{start}">' + "".join(_issue_html(i) for i in issues) + "</ol>"


def render_html(name: str, link: str, result: AuditResult) -> str:
    html = [f"<h2>{escape(name)}</h2>"]
    if link:
        html.append(f'<p><a href="{escape(link, quote=True)}">Открыть файл в Google Диске</a></p>')
    if result.partial_read:
        note = f" {escape(result.partial_note)}" if result.partial_note else ""
        html.append(f"<p><b>{PARTIAL_WARNING}</b>{note}</p>")
    html.append(_group_html(GROUP_A_TITLE, result.group_a, 1))
    html.append(_group_html(GROUP_B_TITLE, result.group_b, len(result.group_a) + 1))
    return "\n".join(html)


def _issue_text(n: int, issue: Issue) -> str:
    lines = [f"{n}. Место в документе: {issue.location or '—'}"]
    problem = _problem_text(issue)
    if issue.quote:
        problem = f"«{issue.quote}» — {problem}"
    lines.append(f"   Проблема: {problem}")
    lines.append("   Варианты решения/перевода:")
    lines += [f"     - {v}" for v in issue.variants] or ["     —"]
    lines.append(f"   Обоснование и стандарты: {issue.rationale or '—'}")
    lines += [f"     * {s}" for s in _standards_text(issue)]
    return "\n".join(lines)


def render_text(name: str, link: str, result: AuditResult) -> str:
    out = [name]
    if link:
        out.append(link)
    if result.partial_read:
        out.append(f"{PARTIAL_WARNING} {result.partial_note}".strip())
    n = 1
    for title, issues in ((GROUP_A_TITLE, result.group_a), (GROUP_B_TITLE, result.group_b)):
        out.append("")
        out.append(title)
        if not issues:
            out.append(f"{NO_ISSUES}.")
        for issue in issues:
            out.append(_issue_text(n, issue))
            n += 1
    return "\n".join(out)
