"""Find files nothing uses any more.

Run from the project root (the folder that contains backend/ and frontend/):
    python tools/find_unused.py

It only READS your files and prints a report. It never deletes anything."""
import re
import sys
from pathlib import Path

ROOT = Path.cwd()
FRONT = ROOT / 'frontend' / 'src'
BACK = ROOT / 'backend'
JS_EXT = ('.js', '.jsx', '.ts', '.tsx')
ASSET_EXT = ('.css', '.svg', '.png', '.jpg', '.jpeg', '.webp', '.gif', '.ico')

# ---------------------------------------------------------------- frontend
IMPORT = re.compile(r"""(?:import|export)\s[^'"]*?from\s*['"]([^'"]+)['"]|import\s*['"]([^'"]+)['"]|import\(\s*['"]([^'"]+)['"]\s*\)|url\(\s*['"]?([^'")]+)['"]?\s*\)""")


def resolve(base, spec):
    """Turn './pages/Home' into a real file path, or None."""
    p = (base.parent / spec).resolve()
    for cand in [p] + [p.with_suffix(e) for e in JS_EXT] + [p / f'index{e}' for e in JS_EXT]:
        if cand.is_file():
            return cand
    if not p.suffix:
        for e in JS_EXT:
            c = Path(str(p) + e)
            if c.is_file():
                return c
    return None


def frontend():
    if not FRONT.exists():
        return None, []
    files = [f for f in FRONT.rglob('*') if f.is_file() and f.suffix in JS_EXT + ASSET_EXT]
    entries = [f for f in files if f.name in ('main.jsx', 'main.js', 'main.tsx', 'index.jsx')]
    seen, stack = set(), list(entries)
    public_refs = set()
    while stack:
        f = stack.pop()
        if f in seen:
            continue
        seen.add(f)
        if f.suffix not in JS_EXT + ('.css',):
            continue
        text = f.read_text(encoding='utf-8', errors='ignore')
        for m in IMPORT.finditer(text):
            spec = next(g for g in m.groups() if g)
            if spec.startswith('/'):
                public_refs.add(spec)
            elif spec.startswith('.'):
                t = resolve(f, spec)
                if t:
                    stack.append(t)
    unused = [f for f in files if f not in seen and f not in entries]
    return len(files), sorted(unused)


# ---------------------------------------------------------------- backend
SKIP_DIRS = {'migrations', '__pycache__', 'venv', '.venv', 'node_modules', 'artifacts', 'data'}
SPECIAL = {'__init__.py', 'manage.py', 'settings.py', 'wsgi.py', 'asgi.py', 'apps.py', 'urls.py', 'admin.py',
           'models.py', 'conftest.py',
           'generate_dataset.py', 'train_model.py'}      # run by hand: python -m shipments.ml.train_model


def backend():
    if not BACK.exists():
        return None, []
    pys = [p for p in BACK.rglob('*.py') if not (set(p.relative_to(BACK).parts) & SKIP_DIRS)]
    corpus = '\n'.join(p.read_text(encoding='utf-8', errors='ignore') for p in pys)
    unused = []
    for p in pys:
        if p.name in SPECIAL or p.name.startswith('test') or 'management' in p.parts:
            continue                               # loaded by Django or by the test runner, not by import
        mod = p.stem
        if not re.search(rf'(from\s+[\w.]*\b{mod}\b\s+import|import\s+[\w.]*\b{mod}\b|from\s+\.\s*import[^\n]*\b{mod}\b|python\s+-m\s+[\w.]*{mod})', corpus):
            unused.append(p)
    return len(pys), sorted(unused)


def rel(p):
    return str(p.relative_to(ROOT))


def main():
    n, un = frontend()
    print('FRONTEND (files that are never imported, starting from main.jsx)')
    if n is None:
        print('  frontend/src not found. Run this from the folder that contains frontend/ and backend/.')
    elif not un:
        print(f'  {n} files checked, nothing unused.')
    else:
        for f in un:
            print('  ', rel(f))
    n, un = backend()
    print('\nBACKEND (python modules that nothing imports)')
    if n is None:
        print('  backend/ not found.')
    elif not un:
        print(f'  {n} files checked, nothing unused.')
    else:
        for f in un:
            print('  ', rel(f))
    print('\nNot checked on purpose: migrations (never delete these), management commands, tests, the ML data and artifacts.')
    print('Review each file before deleting it, and keep a backup. Anything listed here is safe only if you do not run it by hand.')


if __name__ == '__main__':
    sys.exit(main())
