"""Точка входа: python -m audit_agent [опции]."""

from __future__ import annotations

import argparse
import logging
import mimetypes
import re
import sys
from pathlib import Path

from .config import Config
from .document import EXT_TO_MIME, build_document, truncate

log = logging.getLogger("audit_agent")


def _safe_filename(name: str) -> str:
    return re.sub(r"[^\w.\- ]+", "_", name).strip() or "document"


def _save(out_dir: Path, name: str, html: str, text: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    base = out_dir / _safe_filename(name)
    base.with_suffix(".html").write_text(html, encoding="utf-8")
    base.with_suffix(".txt").write_text(text, encoding="utf-8")
    return base.with_suffix(".html")


def audit_local(paths: list[str], out_dir: Path) -> int:
    """Аудит локальных файлов без Google: отчёты сохраняются в out_dir."""
    from .analyzer import Analyzer
    from .render import render_html, render_text

    cfg = Config.from_env(need_google=False)
    analyzer = Analyzer(cfg)
    for p in paths:
        path = Path(p)
        mime = EXT_TO_MIME.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        doc = truncate(build_document(path.name, mime, path.read_bytes()), cfg.max_doc_chars)
        log.info("Анализирую %s", path.name)
        result = analyzer.analyze(doc)
        saved = _save(out_dir, path.stem, render_html(path.name, "", result), render_text(path.name, "", result))
        log.info("Готово: %s (А: %d, Б: %d)", saved, len(result.group_a), len(result.group_b))
    return 0


def audit_drive(max_files: int | None, dry_run: bool, force: bool, out_dir: Path) -> int:
    """Основной сценарий: папка на Google Диске → анализ → письмо в Gmail."""
    from .analyzer import Analyzer
    from .google_services import DriveSource, Mailer, build_services
    from .render import render_html, render_text

    cfg = Config.from_env()
    drive, gmail = build_services(cfg)
    source, mailer = DriveSource(drive), Mailer(gmail)
    limit = max_files or cfg.max_files_per_run

    files = source.list_files(cfg.drive_folder_id)
    log.info("Файлов в папке: %d", len(files))

    pending = []
    for meta in files:
        subject = f"{cfg.subject_prefix}{meta['name']}"
        if not force and mailer.already_sent(subject):
            log.info("Пропускаю (письмо уже отправлено): %s", meta["name"])
            continue
        pending.append((meta, subject))
    if not pending:
        log.info("Новых файлов для обработки нет")
        return 0

    analyzer = Analyzer(cfg)
    errors = 0
    for meta, subject in pending[:limit]:
        try:
            log.info("Анализирую %s", meta["name"])
            doc = truncate(source.fetch(meta), cfg.max_doc_chars)
            result = analyzer.analyze(doc)
            html = render_html(doc.name, doc.link, result)
            text = render_text(doc.name, doc.link, result)
            if dry_run:
                log.info("Пробный запуск, отчёт сохранён: %s", _save(out_dir, doc.name, html, text))
            else:
                mailer.send(cfg.report_email, subject, text, html)
                log.info("Письмо отправлено: %s (А: %d, Б: %d)", subject, len(result.group_a), len(result.group_b))
        except Exception:  # один сбойный файл не должен останавливать остальные
            errors += 1
            log.exception("Ошибка при обработке %s", meta["name"])
    if len(pending) > limit:
        log.info("Оставлено на следующий запуск: %d", len(pending) - limit)
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="audit_agent", description="Аудит технической документации на Claude API")
    parser.add_argument("files", nargs="*", help="Локальные файлы для аудита (без Google Диска и Gmail)")
    parser.add_argument("--max-files", type=int, help="Сколько файлов обработать за запуск (по умолчанию MAX_FILES_PER_RUN)")
    parser.add_argument("--dry-run", action="store_true", help="Не отправлять письма, а сохранить отчёты в --out")
    parser.add_argument("--force", action="store_true", help="Обработать файлы, даже если письмо уже отправлялось")
    parser.add_argument("--out", default="reports", help="Папка для отчётов (по умолчанию reports)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    out_dir = Path(args.out)
    if args.files:
        return audit_local(args.files, out_dir)
    return audit_drive(args.max_files, args.dry_run, args.force, out_dir)


if __name__ == "__main__":
    sys.exit(main())
