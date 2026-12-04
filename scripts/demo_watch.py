"""Live, read-only view of the database for the defence demo (the "CSDL" window).

Shows, refreshed every few seconds, the rows the three demo steps write:
  1. knowledge_documents / document_chunks  - upload, chunking, index version
  2. messages.citations / messages.tool_trace - cited source, lookup_order call
  3. conversations / tickets                - handoff, priority, summary

Opens SQLite in read-only mode, so it never blocks the running backend.
Usage: python scripts/demo_watch.py [--db data/customer_support.db] [--every 3] [--once]
"""
import argparse
import json
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone

VN = timezone(timedelta(hours=7))


def clock(value):
    """Stored timestamps are UTC; show them in Vietnam time."""
    if not value:
        return '-'
    moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(VN).strftime('%d/%m %H:%M:%S')


def short(text, width):
    text = ' '.join(str(text or '').split())
    return text if len(text) <= width else text[:width - 1] + '…'


def documents(db):
    print('1) KHO TRI THỨC  (knowledge_documents + document_chunks)')
    rows = db.execute(
        'SELECT d.id, d.filename, d.status, d.index_version, d.created_at, COUNT(c.id) '
        'FROM knowledge_documents d LEFT JOIN document_chunks c ON c.document_id = d.id '
        'GROUP BY d.id ORDER BY d.created_at DESC LIMIT 3').fetchall()
    for _, name, status, version, created, chunks in rows:
        print(f'   {clock(created)}  {short(name, 42):42}  {status:10}  {chunks:3} đoạn  index {str(version or "-")[:8]}')
    if rows:
        newest = rows[0][0]
        for index, page, content in db.execute(
                'SELECT chunk_index, page, content FROM document_chunks WHERE document_id = ? '
                'ORDER BY chunk_index LIMIT 3', (newest,)):
            where = f'trang {page}' if page else ''
            print(f'      đoạn {index:2} {where:8} {short(content, 80)}')


def messages(db):
    print('\n2) HỘI THOẠI KHÁCH VỪA NHẮN  (messages: citations = nguồn trích dẫn, tool_trace = Tool Calling)')
    latest = db.execute("SELECT conversation_id FROM messages WHERE sender_type = 'customer' "
                        'ORDER BY created_at DESC LIMIT 1').fetchone()
    if not latest:
        return
    channel = db.execute('SELECT channel FROM conversations WHERE id = ?', latest).fetchone()
    print(f'   kênh {channel[0] if channel else "-"}, hội thoại {latest[0][:8]}')
    rows = db.execute(
        'SELECT created_at, sender_type, content, citations, tool_trace FROM messages WHERE conversation_id = ? '
        'ORDER BY created_at DESC LIMIT 8', latest).fetchall()
    for created, sender, content, citations, trace in reversed(rows):
        print(f'   {clock(created)}  {sender:8}  {short(content, 70)}')
        sources = json.loads(citations) if citations else []
        if sources:
            first = sources[0]
            print(f'      ↳ trích dẫn: {first.get("source")} ({first.get("location") or "-"}), '
                  f'score {first.get("score", 0):.2f}, chunk {first.get("chunk_id", "")[-4:]}'
                  + (f' (+{len(sources) - 1} nguồn)' if len(sources) > 1 else ''))
        if trace:
            print(f'      ↳ tool_trace: {json.dumps(json.loads(trace), ensure_ascii=False)}')


def handoffs(db):
    print('\n3) CHUYỂN NHÂN VIÊN  (conversations + tickets)')
    rows = db.execute(
        'SELECT t.created_at, t.status, t.priority, c.status, t.summary FROM tickets t '
        'JOIN conversations c ON c.id = t.conversation_id ORDER BY t.created_at DESC LIMIT 2').fetchall()
    for created, status, priority, conversation, summary in rows:
        print(f'   {clock(created)}  ticket {status:10} ưu tiên {priority:6}  hội thoại {conversation}')
        for line in (summary or '').splitlines()[-4:]:
            print(f'      {short(line, 92)}')


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--db', default='data/customer_support.db')
    parser.add_argument('--every', type=float, default=3.0, help='seconds between refreshes')
    parser.add_argument('--once', action='store_true', help='print once and exit')
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    db = sqlite3.connect(f'file:{args.db}?mode=ro', uri=True)
    while True:
        if not args.once:
            print('\x1b[2J\x1b[H', end='')
        print(f'CSDL {args.db}  (chỉ đọc, cập nhật {datetime.now(VN):%H:%M:%S})\n')
        documents(db)
        messages(db)
        handoffs(db)
        if args.once:
            return
        time.sleep(args.every)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
