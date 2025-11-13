#!/usr/bin/env python3
"""
icloud_mail_agent.py – stabilná verzia
Autor: ChatGPT (GPT-5)
Funkcia: Kontroluje iCloud e-mail každých 10 minút, generuje návrhy odpovedí a ukladá ich do Koncepty.
"""

import time
import imaplib
import email
from email.header import decode_header, make_header
from email.message import EmailMessage
import logging
import os
from openai import OpenAI

# ---------------- CONFIG ----------------
ICLOUD_EMAIL = "igor.melnik@icloud.com"
ICLOUD_IMAP_HOST = "imap.mail.me.com"
ICLOUD_IMAP_PORT = 993
ICLOUD_APP_PASSWORD = "osjl-qfkz-fdgf-ehld"  # Apple app password
DRAFTS_FOLDER = '"Koncepty"'  # presný názov priečinka v iCloude
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
POLL_INTERVAL_SECONDS = 10 * 60  # 10 minút
LOG_FILE = "icloud_mail_agent.log"
MODEL = "gpt-4o-mini"
# ----------------------------------------

logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s"
)

if not OPENAI_API_KEY:
    raise SystemExit("❌ Nastav OPENAI_API_KEY ako premennú prostredia.")

client = OpenAI(api_key=OPENAI_API_KEY)

def connect_imap():
    M = imaplib.IMAP4_SSL(ICLOUD_IMAP_HOST, ICLOUD_IMAP_PORT)
    M.login(ICLOUD_EMAIL, ICLOUD_APP_PASSWORD)
    status, _ = M.select("INBOX")
    if status != "OK":
        raise Exception("Nepodarilo sa otvoriť INBOX.")
    return M

def decode_header_safe(s):
    try:
        return str(make_header(decode_header(s)))
    except Exception:
        return str(s) if s else ""

def fetch_unseen(M):
    typ, data = M.search(None, '(UNSEEN)')
    if typ != "OK" or not data or not data[0]:
        return []
    try:
        return data[0].split()
    except Exception:
        return []

def parse_email(raw):
    msg = email.message_from_bytes(raw)
    subject = decode_header_safe(msg.get("Subject"))
    sender = decode_header_safe(msg.get("From"))
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition"))
            if ctype == "text/plain" and "attachment" not in disp:
                charset = part.get_content_charset() or "utf-8"
                try:
                    body = part.get_payload(decode=True).decode(charset, errors="replace")
                except Exception:
                    body = str(part.get_payload())
                break
    else:
        try:
            charset = msg.get_content_charset() or "utf-8"
            body = msg.get_payload(decode=True).decode(charset, errors="replace")
        except Exception:
            body = str(msg.get_payload())
    return subject, sender, body

def generate_reply(subject, sender, body):
    prompt = f"""
Tvojou úlohou je pripraviť profesionálnu odpoveď na e-mail.
Odpovedz v slovenčine, stručne (3–6 viet), s úctivým tónom.
Zhrň obsah a ak je to vhodné, požiadaj o doplnenie detailov alebo potvrdenie.
Na konci vlož podpis:

S pozdravom,
Igor Melnik

Prijatý e-mail:
Od: {sender}
Predmet: {subject}
Obsah:
{body}
"""
    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": "Si inteligentný e-mailový asistent."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            max_tokens=600
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        logging.error("Chyba pri generovaní odpovede: %s", e)
        return "Nepodarilo sa automaticky vytvoriť odpoveď."

def create_draft(sender, subject, text):
    msg = EmailMessage()
    if not subject.lower().startswith("re:"):
        subject = "Re: " + subject
    msg["From"] = ICLOUD_EMAIL
    msg["To"] = sender
    msg["Subject"] = subject
    msg.set_content(text)
    return msg

def append_draft(M, msg):
    try:
        # ⚡ iCloud nevyžaduje flag, uloží sa priamo do Koncepty
        M.append(DRAFTS_FOLDER, '', imaplib.Time2Internaldate(time.time()), msg.as_bytes())
        return True
    except Exception as e:
        logging.error("Nepodarilo sa uložiť draft: %s", e)
        return False

def main():
    logging.info("✅ iCloud Mail Agent spustený.")
    while True:
        try:
            M = connect_imap()
            uids = fetch_unseen(M)
            logging.info("Nájdených %d nových e-mailov.", len(uids))
            for uid in uids:
                typ, data = M.fetch(uid, '(RFC822)')
                if typ != "OK" or not data or not data[0]:
                    continue
                raw = data[0][1]
                if isinstance(raw, int) or raw is None:
                    continue
                subject, sender, body = parse_email(raw)
                reply = generate_reply(subject, sender, body)
                draft = create_draft(sender, subject, reply)
                if append_draft(M, draft):
                    logging.info("💾 Draft uložený do Koncepty pre: %s", sender)
                    M.store(uid, '+FLAGS', '\\Seen')
            M.logout()
        except Exception as e:
            logging.error("Chyba: %s", e)
        time.sleep(POLL_INTERVAL_SECONDS)

if __name__ == "__main__":
    main()
