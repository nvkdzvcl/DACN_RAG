"""Measure the product tool against draft labels with the real Ollama selector and the demo catalogue.

python -m app.evaluate_products --env-file .env --output evals/products/runs/<name>
Uses an in-memory SQLite catalogue from app/demo/products.json; never reads the user's database.
"""
import argparse
import json
import time
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.migrations import migrate
from app.models.support import Product
from app.rag.ollama import ProviderError, chat_model
from app.services.product_tool import candidates, select_product_tool

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / 'evals/products/cases.jsonl'


def catalogue():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    migrate(engine)
    db = Session(engine)
    data = json.loads((ROOT / 'app/demo/products.json').read_text(encoding='utf-8'))
    for i, item in enumerate(data['products'] if isinstance(data, dict) else data):
        db.add(Product(id=f'p{i}', name=item['name'], category=item['category'], price=item.get('price'),
                       stock=item.get('stock', 10)))
    db.commit()
    return db


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--env-file')
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    if args.env_file:
        load_dotenv(args.env_file, override=True)
    output = Path(args.output)
    if output.exists():
        raise SystemExit(f'{output} đã tồn tại; chọn thư mục mới để không ghi đè kết quả cũ.')
    db = catalogue()
    names = {p.id: p.name for p in db.query(Product)}
    rows, passed = [], 0
    for line in CASES.read_text(encoding='utf-8').splitlines():
        case = json.loads(line)
        found = candidates(db, case['query'])
        started = time.perf_counter()
        route, picked, error = 'rag', [], None
        if found:
            try:
                choice = select_product_tool(case['query'], found)
                if choice:
                    route, picked = 'product_info', [names[i] for i in choice['arguments']['product_ids']]
            except ProviderError as exc:
                route, error = 'provider_error', str(exc)
        ok = route == case['expected'] and (not case['expected_ids'] or set(case['expected_ids']) <= set(picked))
        passed += ok
        rows.append({**case, 'candidates': [f['name'] for f in found], 'route': route, 'picked': picked, 'error': error,
                     'seconds': round(time.perf_counter() - started, 2), 'passed': ok})
        print(('PASS' if ok else 'FAIL'), case['id'], route, picked)
    output.mkdir(parents=True)
    summary = {'model': chat_model(), 'cases': len(rows), 'passed': passed,
               'selector_calls': sum(1 for r in rows if r['candidates'])}
    (output / 'results.json').write_text(json.dumps({'summary': summary, 'rows': rows}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(summary)


if __name__ == '__main__':
    main()
