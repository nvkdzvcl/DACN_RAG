"""Automatic online backups while the API runs (for Railway, where nobody stops the app to back up).

Every BACKUP_INTERVAL_HOURS the API copies the SQLite database with SQLite's online backup API and the
knowledge files (under the document lock, so no upload or delete runs meanwhile) into
BACKUP_DIR/auto-YYYYMMDD-HHMMSS, writes a SHA-256 manifest (format 2) and keeps the newest BACKUP_KEEP.
Qdrant vectors are not copied: the embedded store cannot be copied safely while open, and the vectors
are derived from the knowledge files, so a restore marks documents for re-indexing instead
(python -m app.backup restore handles both formats). Backups on the same volume do not survive losing
the volume; admins download a copy from Cài đặt, and Railway volume backups can add a second copy.
"""
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.engine import make_url

from app.backup import check_database, inventory

log = logging.getLogger(__name__)
NAME = re.compile(r'auto-\d{8}-\d{6}')
CHECK_SECONDS = 600
_create_lock = threading.Lock()
state = {'last_error': None, 'last_run': None}


class Busy(Exception):
    pass


def settings():
    try:
        hours = max(0.0, float(os.getenv('BACKUP_INTERVAL_HOURS', '0') or 0))
        keep = max(1, int(os.getenv('BACKUP_KEEP', '7') or 7))
    except ValueError:
        hours, keep = 0.0, 7
    return {'directory': Path(os.getenv('BACKUP_DIR', 'data/backups/auto')), 'interval_hours': hours, 'keep': keep}


def database_path():
    url = make_url(os.getenv('DATABASE_URL', 'sqlite:///./data/customer_support.db'))
    if url.get_backend_name() != 'sqlite' or not url.database or url.database == ':memory:':
        return None
    return Path(url.database)


def knowledge_path():
    return Path(os.getenv('KNOWLEDGE_PATH', 'data/knowledge_base'))


def listing(root=None):
    """Finished backups, newest first: name, created_at (ISO), size in bytes."""
    root = root or settings()['directory']
    items = []
    if root.is_dir():
        for path in root.iterdir():
            manifest = path / 'manifest.json'
            if path.is_dir() and NAME.fullmatch(path.name) and manifest.is_file():
                try:
                    data = json.loads(manifest.read_text(encoding='utf-8'))
                except ValueError:
                    continue
                size = sum(f.stat().st_size for f in path.rglob('*') if f.is_file())
                items.append({'name': path.name, 'created_at': data.get('created_at'), 'size': size,
                              'documents': sum(1 for name in data.get('files', {}) if name.startswith('knowledge/'))})
    return sorted(items, key=lambda item: item['name'], reverse=True)


def prune(root, keep):
    for item in listing(root)[keep:]:
        shutil.rmtree(root / item['name'], ignore_errors=True)
    # A crash mid-copy leaves a .partial directory; remove those older than a day.
    for path in root.glob('.partial-*'):
        if path.is_dir() and time.time() - path.stat().st_mtime > 86400:
            shutil.rmtree(path, ignore_errors=True)


def create(root=None, keep=None):
    """Makes one backup now. Raises Busy if another backup is running."""
    from app.rag.vector_store import document_lock
    config = settings()
    root, keep = root or config['directory'], keep or config['keep']
    database = database_path()
    if database is None or not database.is_file():
        raise ValueError('Sao lưu tự động chỉ hỗ trợ SQLite dạng file.')
    if not _create_lock.acquire(blocking=False):
        raise Busy('Đang có một lượt sao lưu chạy.')
    try:
        now = datetime.now(timezone.utc)
        name = now.strftime('auto-%Y%m%d-%H%M%S')
        if (root / name).exists():
            raise Busy('Vừa có bản sao lưu cùng thời điểm, thử lại sau vài giây.')
        partial = root / f'.partial-{name}'
        partial.mkdir(parents=True)
        try:
            with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as source, \
                    closing(sqlite3.connect(partial / 'database.sqlite')) as target:
                source.backup(target)
            knowledge = knowledge_path()
            with document_lock:
                if knowledge.is_dir():
                    shutil.copytree(knowledge, partial / 'knowledge')
                else:
                    (partial / 'knowledge').mkdir()
            versions = check_database(partial / 'database.sqlite')
            manifest = {'format': 2, 'kind': 'auto', 'vectors': 'rebuild', 'created_at': now.isoformat(),
                        'schema_versions': versions, 'files': inventory(partial)}
            (partial / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
            partial.rename(root / name)
        except BaseException:
            shutil.rmtree(partial, ignore_errors=True)
            raise
        prune(root, keep)
        state.update(last_error=None, last_run=now.isoformat())
        return next(item for item in listing(root) if item['name'] == name)
    except Busy:
        raise
    except Exception as exc:
        state.update(last_error=f'{type(exc).__name__}: {exc}'[:200], last_run=datetime.now(timezone.utc).isoformat())
        raise
    finally:
        _create_lock.release()


def due(root, hours, now=None):
    newest = listing(root)[:1]
    if not newest:
        return True
    created = datetime.fromisoformat(newest[0]['created_at'])
    return ((now or datetime.now(timezone.utc)) - created).total_seconds() >= hours * 3600


def start():
    """Background thread for the API process; returns (stop event, thread) or None when disabled."""
    config = settings()
    if config['interval_hours'] <= 0 or database_path() is None:
        return None
    stop = threading.Event()

    def run():
        # Wait a minute after startup, then check every CHECK_SECONDS; "due" looks at the newest backup on
        # disk, so redeploys and restarts do not add extra backups.
        delay = 60
        while not stop.wait(delay):
            delay = CHECK_SECONDS
            current = settings()
            try:
                if due(current['directory'], current['interval_hours']):
                    item = create(current['directory'], current['keep'])
                    log.info('Automatic backup %s written (%s bytes)', item['name'], item['size'])
            except Busy:
                pass
            except Exception:
                log.exception('Automatic backup failed')

    thread = threading.Thread(target=run, name='auto-backup', daemon=True)
    thread.start()
    return stop, thread
