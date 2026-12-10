# Preliminary-check: агент аудита технической документации

Python-агент на Claude API. Он проверяет техническую документацию перед переводом и составляет список вопросов к автору.

## Что делает

1. Находит все файлы в указанной папке Google Диска (с учётом пагинации).
2. Пропускает файлы, по которым в «Отправленных» Gmail уже есть письмо с темой `Вопросы к автору: <имя файла>`.
3. Читает документ: Google Docs/Sheets/Slides, PDF (включая сканы и чертежи, Claude читает их визуально), DOCX с таблицами, XLSX, TXT/MD/CSV, изображения.
4. Анализирует его через Claude по методике технического редактора-лингвиста:
   - **Группа А**: лингвистические несоответствия (опечатки, грамматика, терминология, двусмысленности, аббревиатуры);
   - **Группа Б**: технические несоответствия (значения, единицы, допуски, ссылки на стандарты, логика операций, расхождения текста, таблиц и чертежей);
   - для каждого пункта указываются место в документе, проблема с цитатой, 2–3 варианта решения или перевода, обоснование и стандарты;
   - номера стандартов (ГОСТ, ISO, IEC, ASME, ASTM, API) проверяются веб-поиском. Если стандарт не удалось подтвердить, номер не выводится, а в отчёте пишется «стандарт не подтверждён».
5. Отправляет HTML-письмо со сквозной нумерацией вопросов и текстовой копией. Если документ прочитан не полностью, в письме есть предупреждение.

За один запуск обрабатывается не больше 3 файлов (настраивается). Файлы на Диске не изменяются.

## Веб-интерфейс: GitHub Pages и Google Apps Script

Страница `index.html` загружает документы в папку на Google Диске и показывает результаты проверки. Отдельный сервер и ключ API для неё не нужны:

- **Google Apps Script** (`apps-script/`) принимает файлы со страницы, кладёт их в папку и находит письма с отчётами в «Отправленных»;
- **проверку выполняет запланированная задача Claude** по подписке: каждый час она берёт новые файлы из папки и отправляет письмо «Вопросы к автору: <имя файла>»;
- **страница** раз в минуту обновляет список и показывает вопросы группы А и Б, как только письмо появится.

### Настройка Apps Script (один раз)

1. Откройте [script.google.com](https://script.google.com) и создайте новый проект, например «Preliminary-check».
2. Скопируйте содержимое `apps-script/Code.gs` в файл `Code.gs` проекта.
3. В «Настройках проекта» включите «Показывать файл манифеста appsscript.json» и замените его содержимое на `apps-script/appsscript.json`.
4. Там же, в разделе «Свойства скрипта», добавьте:
   - `ACCESS_PASSWORD`: пароль для входа на страницу (придумайте сложный);
   - `FOLDER_ID`: ID папки на Google Диске (часть адреса папки после `/folders/`).
5. Нажмите «Развернуть» → «Новое развертывание» → тип «Веб-приложение». Выполнять от имени: «Я», доступ: «Все». Разрешите доступ к Диску и Gmail (только чтение почты).
6. Скопируйте адрес веб-приложения (заканчивается на `/exec`) и вставьте его в `index.html`, в строку `const API_URL = '';`.

Адрес веб-приложения публичный, поэтому без пароля скрипт ничего не отдаёт и не принимает. После 20 неверных попыток вход блокируется на 10 минут. Размер файла ограничен 20 МБ. После изменения `Code.gs` создайте новое развертывание или обновите версию существующего.

## Установка

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # заполните значения
```

### Доступ к Google

1. В [Google Cloud Console](https://console.cloud.google.com/) создайте проект и включите **Google Drive API** и **Gmail API**.
2. Создайте OAuth Client ID типа **Desktop app** и скачайте `client_secret.json`.
3. Выполните `python scripts/google_authorize.py client_secret.json`, войдите под аккаунтом, которому принадлежат папка и почта, и скопируйте выведенные значения в `.env`.

Права доступа: `drive.readonly`, `gmail.readonly` (для проверки отправленных писем) и `gmail.send`.

## Запуск

```bash
python -m audit_agent                 # папка на Диске → письма
python -m audit_agent --dry-run       # без отправки писем, отчёты сохраняются в reports/
python -m audit_agent --max-files 1   # ограничить число файлов за запуск
python -m audit_agent --force         # обработать файлы повторно
python -m audit_agent spec.pdf a.docx # аудит локальных файлов, нужен только ANTHROPIC_API_KEY
```

## Расписание через GitHub Actions

1. Добавьте секреты репозитория (Settings → Secrets and variables → Actions): `ANTHROPIC_API_KEY`, `DRIVE_FOLDER_ID`, `REPORT_EMAIL`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`.
2. Создайте файл `.github/workflows/audit.yml` (Add file → Create new file) с таким содержимым:

```yaml
name: Аудит документов

on:
  workflow_dispatch:
  schedule:
    - cron: "7 8 * * *"   # 08:07 UTC = 09:07 по Амстердаму зимой

jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -r requirements.txt pytest
      - run: pytest -q
      - run: python -m audit_agent
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          DRIVE_FOLDER_ID: ${{ secrets.DRIVE_FOLDER_ID }}
          REPORT_EMAIL: ${{ secrets.REPORT_EMAIL }}
          GOOGLE_CLIENT_ID: ${{ secrets.GOOGLE_CLIENT_ID }}
          GOOGLE_CLIENT_SECRET: ${{ secrets.GOOGLE_CLIENT_SECRET }}
          GOOGLE_REFRESH_TOKEN: ${{ secrets.GOOGLE_REFRESH_TOKEN }}
```

Если параллельно работает запланированная задача Claude с тем же сценарием, отключите одну из них, чтобы два запуска не обрабатывали одни и те же файлы одновременно.

> Репозиторий публичный: храните ключи, ID папки и адрес почты только в `.env` или в секретах, а не в коде.

## Структура

```
audit_agent/
  __main__.py         CLI и сценарий запуска
  config.py           настройки из окружения
  document.py         чтение форматов
  analyzer.py         запрос к Claude, веб-поиск, разбор JSON
  render.py           HTML и текст письма
  google_services.py  Google Диск и Gmail
  prompts.py          методика аудита
scripts/google_authorize.py
tests/
```

## Тесты

```bash
pip install pytest && pytest -q
```
