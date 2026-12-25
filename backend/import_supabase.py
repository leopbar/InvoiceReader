"""
One-off copy of the old Supabase project into this installation. Supabase is only read.

Needs three variables (the last two are usually in backend/.env already):
    SUPABASE_DB_URL             Supabase dashboard -> Connect -> "Session pooler" connection string
    SUPABASE_URL                https://<project>.supabase.co, to download the documents
    SUPABASE_SERVICE_ROLE_KEY   for the downloads and to decrypt the stored Anthropic key

    docker compose run --rm -e SUPABASE_DB_URL="postgresql://...:[YOUR-PASSWORD]@..." backend python -m backend.import_supabase

Paste the string as the dashboard shows it: the script asks for the password, so it stays out
of the command history. Users keep their passwords. Safe to run again: whatever is already here is left as it is.
"""
import os
import re
import sys
import urllib.error
import urllib.request
from getpass import getpass
from typing import Optional

import psycopg
from cryptography.fernet import InvalidToken
from psycopg import Connection, sql

from backend.document_store import documents_dir, is_valid_document_id
from backend.settings_service import encrypt_secret, fernet_for

TABLES = ["suppliers", "invoices", "invoice_items", "invoice_addresses"]   # parents before children
BUCKET = "invoice-documents"
PLACEHOLDER = "[YOUR-PASSWORD]"


def _columns(conn: Connection, table: str) -> set:
    rows = conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = %s",
        (table,),
    )
    return {name for (name,) in rows}


def copy_table(old: Connection, new: Connection, table: str) -> bool:
    # Values travel as text, so numbers, dates and JSON arrive exactly as they were stored.
    columns = sorted(_columns(old, table) & _columns(new, table))
    rows = old.execute(sql.SQL("SELECT {} FROM public.{}").format(
        sql.SQL(", ").join(sql.SQL("{}::text").format(sql.Identifier(c)) for c in columns), sql.Identifier(table),
    )).fetchall()
    with new.cursor() as cursor:
        cursor.executemany(sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT (id) DO NOTHING").format(
            sql.Identifier(table),
            sql.SQL(", ").join(map(sql.Identifier, columns)),
            sql.SQL(", ").join(sql.Placeholder() for _ in columns),
        ), rows)
    ids = [row[columns.index("id")] for row in rows]
    (present,) = new.execute(
        sql.SQL("SELECT count(*) FROM {} WHERE id = ANY(%s::uuid[])").format(sql.Identifier(table)), (ids,)
    ).fetchone()
    print(f"{table:18} {len(rows):6} in Supabase, {present:6} here")
    return present == len(rows)


def copy_users(old: Connection, new: Connection) -> bool:
    rows = old.execute(
        """
        SELECT u.id::text, u.email, NULLIF(u.encrypted_password, ''),
               CASE WHEN r.role = 'admin' THEN 'admin' ELSE 'user' END, u.created_at::text
        FROM auth.users u LEFT JOIN public.user_roles r ON r.user_id = u.id
        WHERE u.email IS NOT NULL AND u.deleted_at IS NULL
        """
    ).fetchall()
    present = 0
    for row in rows:
        added = new.execute(
            "INSERT INTO users (id, email, password_hash, role, created_at) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT DO NOTHING", row,
        ).rowcount
        if not added:
            print(f"  user {row[1]} already exists here: kept with the current password and role")
        present += new.execute("SELECT count(*) FROM users WHERE lower(email) = lower(%s)", (row[1],)).fetchone()[0]
    print(f"{'users':18} {len(rows):6} in Supabase, {present:6} here")
    return present == len(rows)


def _decrypt_old_key(token: str) -> Optional[str]:
    """The old backend used SETTINGS_ENCRYPTION_KEY or, without it, the service-role key."""
    for name in ("SETTINGS_ENCRYPTION_KEY", "SUPABASE_SERVICE_ROLE_KEY"):
        try:
            return fernet_for(os.environ[name]).decrypt(token.encode("utf-8")).decode("utf-8")
        except (KeyError, InvalidToken):
            continue
    return None


def copy_settings(old: Connection, new: Connection) -> None:
    row = None
    if _columns(old, "app_settings"):
        row = old.execute(
            "SELECT model, effort, fallback_model, updated_by, api_key_encrypted FROM public.app_settings WHERE id = 'llm'"
        ).fetchone()
    if not row:
        print("AI settings        none in Supabase")
        return
    *values, token = row
    api_key = _decrypt_old_key(token) if token else None
    added = new.execute(
        "INSERT INTO app_settings (id, model, effort, fallback_model, updated_by, api_key_encrypted) "
        "VALUES ('llm', %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
        (*values, encrypt_secret(api_key) if api_key else None),
    ).rowcount
    print("AI settings        " + ("copied" if added else "already set here, kept"))
    if token and not api_key:
        print("  the stored Anthropic key could not be decrypted: enter it again on the Settings screen")


def _download(name: str) -> bytes:
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    request = urllib.request.Request(
        f"{os.environ['SUPABASE_URL'].rstrip('/')}/storage/v1/object/{BUCKET}/{name}",
        headers={"apikey": key, "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def copy_documents(old: Connection, new: Connection) -> bool:
    """Files of the saved invoices only; uploads that never became an invoice stay behind."""
    wanted = {d for (d,) in new.execute("SELECT document_id FROM invoices") if is_valid_document_id(d)}
    names = [n for (n,) in old.execute("SELECT name FROM storage.objects WHERE bucket_id = %s", (BUCKET,))]
    found = copied = 0
    for name in names:
        document_id, _, filename = name.partition("/")
        if document_id not in wanted or not re.fullmatch(r"[a-z0-9-]+\.[a-z0-9]+", filename):
            continue
        found += 1
        target = documents_dir() / document_id / filename
        if not target.exists():
            try:
                content = _download(name)
            except (urllib.error.URLError, KeyError) as e:
                print(f"  could not download {name}: {e}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_name(f"{filename}.partial")
            partial.write_bytes(content)
            partial.rename(target)
        copied += 1
    print(f"{'document files':18} {found:6} in Supabase, {copied:6} here")
    missing = sorted(d for d in wanted if not (documents_dir() / d).is_dir())
    if missing:
        print(f"  documents of saved invoices that were not found: {', '.join(missing)}")
    return copied == found and not missing


def main() -> int:
    if not os.environ.get("SUPABASE_DB_URL"):
        print(__doc__)
        return 1
    url, password = os.environ["SUPABASE_DB_URL"], {}
    if PLACEHOLDER in url:
        url = url.replace(f":{PLACEHOLDER}", "")
        password = {"password": getpass("Supabase database password: ")}
    with psycopg.connect(url, connect_timeout=15, **password) as old, psycopg.connect() as new:
        old.read_only = True
        complete = [copy_table(old, new, table) for table in TABLES]
        complete.append(copy_users(old, new))
        copy_settings(old, new)
        new.commit()   # rows are safe even if a download fails below
        complete.append(copy_documents(old, new))
    print("Everything was copied." if all(complete) else "INCOMPLETE: see the lines above, then run this again.")
    return 0 if all(complete) else 1


if __name__ == "__main__":
    sys.exit(main())
