#!/usr/bin/env python3
"""SynapXis 成果物の機械チェック。

記事（HTML）・スライド（PPTX）・文書（DOCX）・テキスト（MD/TXT）から本文を取り出し、
保存済みの作法のうち機械で判定できるものを検出する。目で見るのは論旨と表現だけにするための関門。

使い方:
  python3 synapxis_check.py <ファイル...> [--kind article|slide|contract|external|internal]
                            [--rules rules.yaml] [--extra-rules private.yaml] [--json out.json]
終了コード: NG が1件以上なら 1、それ以外は 0。

規則は rules.yaml に置く。社名・顧客名・機密の数値など公開リポジトリに置けないものは
--extra-rules で別ファイル（非公開）から足す。
"""
import argparse, json, os, re, sys
from dataclasses import dataclass, field, asdict

try:
    import yaml
except ImportError:  # PyYAML が無い環境でも最低限動くように
    yaml = None


@dataclass
class Block:
    where: str          # 「スライド3」「段落12」「h2」など、人が探せる位置
    text: str
    kind: str = 'body'  # body / heading / note / footnote / comment / caption
    size_pt: float | None = None


@dataclass
class Finding:
    level: str          # NG / 要確認 / 推敲
    rule: str
    where: str
    excerpt: str
    fix: str = ''


# ---------------------------------------------------------------- 本文の取り出し

def blocks_html(path):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(open(path, encoding='utf-8').read(), 'lxml')
    for t in soup(['script', 'style', 'noscript']):
        t.decompose()
    root = soup.find('article') or soup.find('main') or soup.body
    out, n = [], 0
    tags = ['h1', 'h2', 'h3', 'h4', 'p', 'li', 'figcaption', 'td', 'th', 'dt', 'dd', 'blockquote', 'div']
    for el in root.find_all(tags):
        if el.name == 'div' and el.find(tags + ['svg', 'figure', 'section', 'ul', 'ol', 'dl', 'table']):
            continue
        if el.find_parent(['p', 'li', 'td', 'th', 'dd', 'figcaption', 'blockquote']):
            continue
        if el.find_parent(['nav', 'header', 'footer']):
            continue
        t = re.sub(r'\s+', ' ', el.get_text(' ', strip=True))
        if not t:
            continue
        n += 1
        kind = 'heading' if el.name in ('h1', 'h2', 'h3', 'h4') else 'body'
        if el.name in ('dt', 'dd', 'figcaption'):
            kind = 'footnote'
        out.append(Block(f'{el.name}#{n}', t, kind))
    # 本文の太字（記事では使わない）
    for b in root.find_all(['strong', 'b']):
        if b.find_parent(['nav', 'header', 'footer', 'svg']):
            continue
        out.append(Block('太字', b.get_text(strip=True), 'bold'))
    # 図版内の文字
    for i, t in enumerate(root.find_all('text')):
        s = t.get_text(' ', strip=True)
        if s:
            out.append(Block(f'図版text#{i+1}', s, 'caption'))
    return out


def blocks_pptx(path):
    from pptx import Presentation
    from pptx.util import Emu
    prs = Presentation(path)
    H = prs.slide_height
    out = []
    for si, slide in enumerate(prs.slides, 1):
        for shp in slide.shapes:
            frames = []
            if shp.has_text_frame:
                frames.append(shp.text_frame)
            if getattr(shp, 'has_table', False) and shp.has_table:
                for row in shp.table.rows:
                    for cell in row.cells:
                        frames.append(cell.text_frame)
            for tf in frames:
                for p in tf.paragraphs:
                    t = ''.join(r.text for r in p.runs).strip()
                    if not t:
                        continue
                    sizes = [r.font.size.pt for r in p.runs if r.font.size]
                    size = min(sizes) if sizes else None
                    # 下端 12% より下にある箱は脚注・用語解説として扱う（文字サイズの規則の対象外）
                    low = shp.top is not None and H and (shp.top > H * 0.88)
                    kind = 'footnote' if low or t.startswith(('※', '注', '出典', '用語', '*')) else 'body'
                    out.append(Block(f'スライド{si}', t, kind, size))
        if slide.has_notes_slide:
            nt = slide.notes_slide.notes_text_frame.text.strip()
            if nt:
                out.append(Block(f'スライド{si}ノート', nt, 'note'))
    return out


def blocks_docx(path):
    import docx
    d = docx.Document(path)
    out = []
    for i, p in enumerate(d.paragraphs, 1):
        if p.text.strip():
            kind = 'heading' if p.style.name.lower().startswith(('heading', '見出し', 'title')) else 'body'
            out.append(Block(f'段落{i}', p.text.strip(), kind))
    for ti, tb in enumerate(d.tables, 1):
        for r in tb.rows:
            for c in r.cells:
                if c.text.strip():
                    out.append(Block(f'表{ti}', c.text.strip(), 'body'))
    # コメント（相手に渡すファイルでは宛先の確認が要る）
    try:
        part = d.part.package.part_related_by
    except Exception:
        part = None
    import zipfile
    with zipfile.ZipFile(path) as z:
        if 'word/comments.xml' in z.namelist():
            xml = z.read('word/comments.xml').decode('utf-8')
            for i, m in enumerate(re.finditer(r'<w:comment [^>]*>(.*?)</w:comment>', xml, re.S), 1):
                t = re.sub(r'<[^>]+>', '', m.group(1)).strip()
                out.append(Block(f'コメント{i}', t, 'comment'))
    return out


def blocks_text(path):
    out = []
    for i, line in enumerate(open(path, encoding='utf-8').read().splitlines(), 1):
        s = line.strip()
        if s:
            out.append(Block(f'{i}行', s, 'heading' if s.startswith('#') else 'body'))
    return out


def extract(path):
    ext = os.path.splitext(path)[1].lower()
    return {'.html': blocks_html, '.htm': blocks_html, '.pptx': blocks_pptx,
            '.docx': blocks_docx}.get(ext, blocks_text)(path)


# ---------------------------------------------------------------- 規則の適用

def load_rules(paths):
    rules = []
    for p in paths:
        if not p or not os.path.exists(p):
            continue
        txt = open(p, encoding='utf-8').read()
        data = yaml.safe_load(txt) if yaml else json.loads(txt)
        rules += data.get('rules', [])
    return rules


def applies(rule, kind):
    k = rule.get('kinds')
    return not k or kind in k or 'all' in k


def run(path, kind, rules, min_pt=13.0):
    blocks = extract(path)
    found = []
    for r in rules:
        if not applies(r, kind):
            continue
        targets = r.get('targets', ['body', 'heading', 'caption'])
        pat = re.compile(r['pattern'])
        unless = re.compile(r['unless']) if r.get('unless') else None
        for b in blocks:
            if b.kind not in targets:
                continue
            for m in pat.finditer(b.text):
                ctx = b.text[max(0, m.start() - 20): m.end() + 20]
                if unless and unless.search(ctx):
                    continue
                found.append(Finding(r.get('level', '推敲'), r['name'], b.where, ctx, r.get('fix', '')))
    # 構造の規則
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.html', '.htm') and kind == 'article':
        for b in blocks:
            if b.kind == 'bold':
                found.append(Finding('推敲', '本文の太字', b.where, b.text[:40], '記事本文では太字を使わない'))
    if ext == '.pptx':
        for b in blocks:
            if b.kind == 'body' and b.size_pt and b.size_pt < min_pt:
                found.append(Finding('NG', f'本文{min_pt:g}pt未満', b.where, f'{b.size_pt:g}pt: {b.text[:40]}',
                                     '本文要素は13pt前後を下限にする（用語解説・脚注は対象外）'))
    if ext == '.docx' and kind in ('contract', 'external'):
        for b in blocks:
            if b.kind == 'comment':
                found.append(Finding('要確認', 'コメントの宛先', b.where, b.text[:80],
                                     '相手に向けたコメントだけが残っているか。手の内・当社都合が透けないか'))
    # 同じ語の近接重複（同一文で4字以上の語が2回）。文書全体で頻出する語は主題語として除く
    from collections import Counter
    freq = Counter(w for b in blocks if b.kind in ('body', 'heading') for w in re.findall(r'[一-龥ァ-ヴー]{4,}', b.text))
    for b in blocks:
        if b.kind not in ('body', 'heading'):
            continue
        for s in re.split(r'(?<=[。！？])', b.text):
            words = re.findall(r'[一-龥ァ-ヴー]{4,}', s)
            dup = {w for w in words if words.count(w) > 1 and freq[w] < 4}
            if dup and len(s) < 90:
                found.append(Finding('推敲', '語の近接重複', b.where, s[:70], f'「{"・".join(sorted(dup))}」が同じ文で重なる'))
    return blocks, found


ORDER = {'NG': 0, '要確認': 1, '推敲': 2}


def report(path, found):
    lines = [f'## {os.path.basename(path)}  NG {sum(f.level=="NG" for f in found)} / '
             f'要確認 {sum(f.level=="要確認" for f in found)} / 推敲 {sum(f.level=="推敲" for f in found)}']
    for f in sorted(found, key=lambda x: (ORDER.get(x.level, 9), x.rule)):
        lines.append(f'- [{f.level}] {f.rule} | {f.where} | 「{f.excerpt}」' + (f' → {f.fix}' if f.fix else ''))
    return '\n'.join(lines)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='+')
    ap.add_argument('--kind', default='article', choices=['article', 'slide', 'contract', 'external', 'internal'])
    ap.add_argument('--rules', default=os.path.join(here, 'rules.yaml'))
    ap.add_argument('--extra-rules', default=os.environ.get('SYNAPXIS_PRIVATE_RULES', ''))
    ap.add_argument('--min-pt', type=float, default=13.0)
    ap.add_argument('--json')
    a = ap.parse_args()
    rules = load_rules([a.rules, a.extra_rules])
    allf, ng = {}, 0
    for p in a.files:
        _, found = run(p, a.kind, rules, a.min_pt)
        allf[p] = [asdict(f) for f in found]
        ng += sum(f.level == 'NG' for f in found)
        print(report(p, found))
        print()
    if a.json:
        json.dump(allf, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    sys.exit(1 if ng else 0)


if __name__ == '__main__':
    main()
