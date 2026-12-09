"""Работа с Google Диском и Gmail через официальные API."""

from __future__ import annotations

import base64
import io
import logging
from email.message import EmailMessage

from .config import Config
from .document import Document, build_document

log = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]

FOLDER_MIME = "application/vnd.google-apps.folder"
# Файлы Google Workspace экспортируются в текстовые форматы
EXPORT_MIME = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
    "application/vnd.google-apps.presentation": "text/plain",
}


def build_services(cfg: Config):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = Credentials(
        token=None,
        refresh_token=cfg.google_refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=cfg.google_client_id,
        client_secret=cfg.google_client_secret,
        scopes=SCOPES,
    )
    drive = build("drive", "v3", credentials=creds, cache_discovery=False)
    gmail = build("gmail", "v1", credentials=creds, cache_discovery=False)
    return drive, gmail


class DriveSource:
    def __init__(self, drive):
        self.drive = drive

    def list_files(self, folder_id: str) -> list[dict]:
        """Все файлы (не папки), лежащие непосредственно в папке, с учётом пагинации."""
        query = f"'{folder_id}' in parents and mimeType != '{FOLDER_MIME}' and trashed = false"
        files, token = [], None
        while True:
            resp = (
                self.drive.files()
                .list(
                    q=query,
                    fields="nextPageToken, files(id, name, mimeType, webViewLink, size)",
                    pageSize=100,
                    pageToken=token,
                    orderBy="createdTime",
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            files.extend(resp.get("files", []))
            token = resp.get("nextPageToken")
            if not token:
                return files

    def fetch(self, meta: dict) -> Document:
        mime = meta["mimeType"]
        extra = {"file_id": meta["id"], "link": meta.get("webViewLink", "")}
        if mime in EXPORT_MIME:
            export_mime = EXPORT_MIME[mime]
            data = self.drive.files().export(fileId=meta["id"], mimeType=export_mime).execute()
            return build_document(meta["name"], export_mime, data, **extra)

        from googleapiclient.http import MediaIoBaseDownload

        buf = io.BytesIO()
        request = self.drive.files().get_media(fileId=meta["id"], supportsAllDrives=True)
        downloader = MediaIoBaseDownload(buf, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return build_document(meta["name"], mime, buf.getvalue(), **extra)


class Mailer:
    def __init__(self, gmail):
        self.gmail = gmail

    def already_sent(self, subject: str) -> bool:
        """Есть ли среди отправленных письмо с точно такой темой."""
        safe = subject.replace('"', " ")
        resp = self.gmail.users().messages().list(userId="me", q=f'in:sent subject:"{safe}"', maxResults=20).execute()
        for item in resp.get("messages", []):
            msg = (
                self.gmail.users()
                .messages()
                .get(userId="me", id=item["id"], format="metadata", metadataHeaders=["Subject"])
                .execute()
            )
            headers = msg.get("payload", {}).get("headers", [])
            if any(h["name"].lower() == "subject" and h["value"].strip() == subject.strip() for h in headers):
                return True
        return False

    def send(self, to: str, subject: str, text: str, html: str) -> str:
        msg = EmailMessage()
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(text)
        msg.add_alternative(html, subtype="html")
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        sent = self.gmail.users().messages().send(userId="me", body={"raw": raw}).execute()
        return sent.get("id", "")
