"""
gmail_reader.py
Handles Gmail OAuth and fetches newsletter threads.

First run: opens a browser for Google sign-in → saves token.json
Subsequent runs: loads token.json silently, refreshes if expired.
"""

import os
import base64
import email
from datetime import datetime, timedelta

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = "token.json"


def _get_service():
    """Authenticate and return a Gmail API service object."""
    creds = None

    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            print("  Refreshing Gmail token...")
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_FILE):
                raise FileNotFoundError(
                    "credentials.json not found in the current directory.\n"
                    "Download it from Google Cloud Console → APIs & Services "
                    "→ Credentials → your OAuth client → Download JSON.\n"
                    "Rename it to credentials.json and place it here."
                )
            print("  Opening browser for Gmail sign-in (first run only)...")
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)

        with open(TOKEN_FILE, "w") as token:
            token.write(creds.to_json())
        print("  Gmail token saved to token.json")

    return build("gmail", "v1", credentials=creds)


def _decode_body(payload):
    """Recursively extract plain text body from a Gmail message payload."""
    body = ""
    if payload.get("mimeType") == "text/plain":
        data = payload.get("body", {}).get("data", "")
        if data:
            body += base64.urlsafe_b64decode(data).decode("utf-8", errors="ignore")
    elif "parts" in payload:
        for part in payload["parts"]:
            body += _decode_body(part)
    return body


def fetch_newsletter_threads(senders: list[dict], days: int) -> list[dict]:
    """
    Search Gmail for threads from the given senders in the last N days.
    Returns a list of dicts: {name, sender, subject, date, body}
    """
    service = _get_service()
    results = []

    after_date = (datetime.now() - timedelta(days=days)).strftime("%Y/%m/%d")

    for source in senders:
        sender = source["sender"]
        name = source["name"]
        query = f"from:{sender} after:{after_date}"

        print(f"  Searching Gmail: {name}...")
        try:
            response = service.users().threads().list(
                userId="me", q=query, maxResults=10
            ).execute()
            threads = response.get("threads", [])

            for thread in threads:
                thread_data = service.users().threads().get(
                    userId="me", id=thread["id"], format="full"
                ).execute()

                messages = thread_data.get("messages", [])
                if not messages:
                    continue

                msg = messages[0]
                headers = {h["name"]: h["value"] for h in msg["payload"].get("headers", [])}
                subject = headers.get("Subject", "(no subject)")
                date = headers.get("Date", "")
                body = _decode_body(msg["payload"])

                # Skip welcome / confirmation emails (too short to be content)
                if len(body.strip()) < 300:
                    continue

                results.append({
                    "type": "newsletter",
                    "name": name,
                    "sender": sender,
                    "subject": subject,
                    "date": date,
                    "body": body[:8000],  # cap at 8k chars per email
                })

        except Exception as e:
            print(f"  Warning: could not fetch from {name}: {e}")

    print(f"  Fetched {len(results)} newsletter threads from Gmail")
    return results