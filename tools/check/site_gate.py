#!/usr/bin/env python3
"""synapxis.jp へ反映する前の関門。

変更された記事（insights/*.html）について、反映前の版（既定は origin/main）と比べて
  1. 数値の突合   … 本文から消えた数字・新しく現れた数字を一覧にする（数字を黙って変えない）
  2. 作法の機械チェック … synapxis_check.py の規則
  3. 構造の確認   … リンク切れ・シェア画像・サイトマップと記事一覧への掲載・公開フォルダの不要ファイル
  4. はみ出し     … Playwright があれば、明暗×PC・スマホで横はみ出しを検出
を行い、Markdown の報告を出す。NG が1件でもあれば終了コード 1。

使い方（サイトのリポジトリ直下で）:
  python3 tools/check/site_gate.py                 # origin/main との差分を対象
  python3 tools/check/site_gate.py --base HEAD~1   # 直前の版と比べる
  python3 tools/check/site_gate.py --all           # 全記事
"""
import argparse, collections, glob, os, re, subprocess, sys
from urllib.parse import urljoin, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import synapxis_check as sc  # noqa: E402

NUM = re.compile(r'[0-9][0-9,.]*(?:\s*(?:%|％|pt|ポイント|倍|万|億|千|円|人|件|社|県|年度?|月|日|回|位|店|施設|室|泊|分|時間|歳|代|割))?')


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True).stdout


def article_text(html):
    import tempfile
    with tempfile.NamedTemporaryFile('w', suffix='.html', delete=False, encoding='utf-8') as f:
        f.write(html)
        p = f.name
    try:
        return '\n'.join(b.text for b in sc.blocks_html(p) if b.kind != 'bold')
    finally:
        os.unlink(p)


def numbers(text):
    return collections.Counter(m.group(0).replace(' ', '') for m in NUM.finditer(text)
                               if not re.fullmatch(r'[0-9]', m.group(0)))  # 1桁の裸の数字（連番など）は除く


def sentences(text):
    return {s.strip() for s in re.split(r'(?<=[。！？])|\n', text) if len(s.strip()) >= 12}


def reverted(path, base, new_sents, depth=30):
    """過去の版で一度消した文が、今回また現れていないか（古いファイルで上書きした先祖返りの検出）。"""
    revs = sh('git', 'log', f'-{depth}', '--format=%H', base, '--', path).split()
    removed, prev = set(), None
    for h in reversed(revs):  # 古い順
        cur = sentences(article_text(sh('git', 'show', f'{h}:{path}')))
        if prev is not None:
            removed |= prev - cur
        removed -= cur  # 後で戻した文は対象外
        prev = cur
    old = prev or set()
    return sorted((new_sents - old) & removed)


def changed_files(base, all_):
    if all_:
        return sorted(glob.glob('insights/20*.html'))
    out = sh('git', 'diff', '--name-only', base, '--', 'insights/')
    return sorted(f for f in out.split() if re.match(r'insights/20.*\.html$', f) and os.path.exists(f))


def structure(path):
    from bs4 import BeautifulSoup
    s = BeautifulSoup(open(path, encoding='utf-8').read(), 'lxml')
    b = os.path.basename(path)
    issues = []
    sm = open('sitemap.xml', encoding='utf-8').read() if os.path.exists('sitemap.xml') else ''
    idx = open('insights/index.html', encoding='utf-8').read() if os.path.exists('insights/index.html') else ''
    if b not in sm:
        issues.append(('NG', 'サイトマップに未掲載', b))
    if b not in idx:
        issues.append(('NG', '記事一覧に未掲載', b))
    og = s.find('meta', property='og:image')
    if not og:
        issues.append(('NG', 'シェア画像の指定がない', b))
    elif not os.path.exists(urlparse(og['content']).path.lstrip('/')):
        issues.append(('NG', 'シェア画像のファイルがない', og['content']))
    for a in s.find_all('a', href=True):
        h = a['href']
        if h.startswith(('http', 'mailto', '#', 'tel')):
            continue
        p = urljoin('/insights/' + b, h).split('#')[0].lstrip('/') or 'index.html'
        if p.endswith('/'):
            p += 'index.html'
        if not os.path.exists(p):
            issues.append(('NG', 'リンク切れ', h))
    return issues


def overflow(paths):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return [('推敲', 'はみ出し確認を省略', 'Playwright が無い環境')]
    js = '''()=>{const W=document.documentElement.clientWidth;const r=[];
      document.querySelectorAll('body *').forEach(e=>{const b=e.getBoundingClientRect();
      if(b.width>0&&b.right>W+1&&!e.closest('svg'))r.push(e.tagName.toLowerCase()+'.'+e.className)});return r.slice(0,3)}'''
    res = []
    with sync_playwright() as p:
        br = p.chromium.launch()
        for scheme in ('light', 'dark'):
            for w, tag in ((1280, 'PC'), (390, 'スマホ')):
                pg = br.new_page(viewport={'width': w, 'height': 900}, color_scheme=scheme)
                for path in paths:
                    pg.goto('file://' + os.path.abspath(path), wait_until='load')
                    ov = pg.evaluate(js)
                    if ov:
                        res.append(('NG', f'横はみ出し（{scheme}・{tag}）', f'{os.path.basename(path)}: {ov}'))
                pg.close()
        br.close()
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='origin/main')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--no-render', action='store_true')
    ap.add_argument('--out', default='')
    ap.add_argument('--allow-restore', action='store_true',
                    default='復元' in os.environ.get('PR_TITLE', ''),
                    help='意図して過去の文を戻す場合（PRの題名に【復元】を入れても有効）')
    a = ap.parse_args()
    rules = sc.load_rules([os.path.join(HERE, 'rules.yaml'), os.environ.get('SYNAPXIS_PRIVATE_RULES', '')])
    files = changed_files(a.base, a.all)
    lines, ng = [f'# 反映前の関門（比較元: {a.base if not a.all else "全記事"}）', ''], 0

    stray = [f for f in glob.glob('insights/*') if not re.search(r'\.(html|png|jpg|jpeg|svg|webp|css|js)$', f)]
    if stray:
        lines += ['## 公開フォルダの不要ファイル'] + [f'- [NG] {f}' for f in stray] + ['']
        ng += len(stray)
    if not files:
        lines.append('変更された記事はありません。')

    for f in files:
        lines.append(f'## {f}')
        old = sh('git', 'show', f'{a.base}:{f}') if not a.all else ''
        if old:
            na, nb = numbers(article_text(old)), numbers(article_text(open(f, encoding='utf-8').read()))
            lost, gained = na - nb, nb - na
            if lost or gained:
                lines.append('- [要確認] 数値の出入り（消えた数字・増えた数字が意図どおりか。記事の誤りは正しい値に直し、プルリクエストに理由を書く）')
                if lost:
                    lines.append('  - 消えた: ' + '、'.join(f'{k}×{v}' if v > 1 else k for k, v in lost.items()))
                if gained:
                    lines.append('  - 増えた: ' + '、'.join(f'{k}×{v}' if v > 1 else k for k, v in gained.items()))
            olds, news = sentences(article_text(old)), sentences(article_text(open(f, encoding='utf-8').read()))
            gone = sorted(olds - news)
            if gone:
                lines.append(f'- [要確認] 消えた文 {len(gone)} / 増えた文 {len(news - olds)}（主な消えた文）')
                lines += [f'  - {s[:80]}' for s in gone[:5]]
            back = reverted(f, a.base, news)
            if back and a.allow_restore:
                lines.append('- [要確認] 過去の版で消した文を戻している（復元の指定あり。意図どおりの復元か）')
                lines += [f'  - {s[:80]}' for s in back[:5]]
            elif back:
                ng += 1
                lines.append('- [NG] 先祖返り：過去の版で消した文が戻っている（古いファイルで上書きしていないか。意図した復元なら、プルリクエストの題名に【復元】を入れる）')
                lines += [f'  - {s[:80]}' for s in back[:5]]
        else:
            lines.append('- 新規の記事（比較元なし）')
        for lv, name, where in structure(f):
            lines.append(f'- [{lv}] {name} | {where}')
            ng += lv == 'NG'
        _, found = sc.run(f, 'article', rules)
        for x in sorted(found, key=lambda x: sc.ORDER.get(x.level, 9)):
            lines.append(f'- [{x.level}] {x.rule} | {x.where} | 「{x.excerpt}」' + (f' → {x.fix}' if x.fix else ''))
            ng += x.level == 'NG'
        lines.append('')

    if files and not a.no_render:
        ov = overflow(files)
        if ov:
            lines.append('## はみ出し')
            for lv, name, where in ov:
                lines.append(f'- [{lv}] {name} | {where}')
                ng += lv == 'NG'
    lines.append('')
    lines.append(f'**判定: {"NG あり（反映しない）" if ng else "関門を通過"}**（NG {ng} 件）')
    rep = '\n'.join(lines)
    print(rep)
    if a.out:
        open(a.out, 'w', encoding='utf-8').write(rep)
    sys.exit(1 if ng else 0)


if __name__ == '__main__':
    main()
