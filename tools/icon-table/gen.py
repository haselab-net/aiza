import os,json,re,sys,html,subprocess,glob,collections,urllib.parse
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from map import M, NO_EMOJI, DUP_OK, svg_file
LUCIDE=sys.argv[1]  # an unpacked lucide-static package directory
REPO=sys.argv[2] if len(sys.argv)>2 else '.'
VER='1.92.0'
d={k:(v,f,c) for k,v,f,c in json.load(open(os.environ.get('CTX','ctx.json')))}
# one to one: no Lucide name in two rows, not even among the candidates
seen={}
for r in M:
    s_,ls=r[0],r[3]
    for n in ls:
        assert n not in seen or {seen[n], s_} <= DUP_OK.get(n, set()), f'{n} in both {seen[n]} and {s_}'
        seen[n]=s_
# a mark ctx.py did not count (outside its ranges)
for s in [r[0] for r in M if r[0] not in d and r[3]]:
    cnt=0; files=set(); cx=[]
    for f in sorted(glob.glob(REPO+'/static/*.js')+[REPO+'/static/index.html']):
        for i,l in enumerate(open(f),1):
            st=l.strip()
            if st.startswith(('//','*','/*','<!--')) or re.match(r'\s*(en|"zh-CN")\s*:',l): continue
            if s in l:
                cnt+=l.count(s); fn=f.split('/')[-1]; files.add(fn)
                if len(cx)<6: cx.append(f"{fn}:{i}: {st[:150]}")
    d[s]=(cnt,sorted(files),cx)
def svg(n):
    t=open(svg_file(LUCIDE,n)).read()
    t=re.sub(r'<!--.*?-->\s*','',t,flags=re.S)
    t=re.sub(r'\s*class="[^"]*"','',t)
    return re.sub(r'\s+',' ',t).replace('> <','><').strip()
KIND={'op':('操作','op'),'mark':('印','mark'),'text':('字','text')}
def drawn(ref):
    how,_,at=ref.partition(':')
    if not at: return ''.join(svg(n) for n in ref.split())
    if how=='fill': return svg(at).replace('fill="none"','fill="currentColor"')
    if how=='css':
        t=open(f'{REPO}/static/style.css',encoding='utf-8').read(); t=urllib.parse.unquote(re.search(re.escape(at)+r':\s*url\("data:image/svg\+xml,([^"]+)"',t).group(1))
        return re.sub(r'<svg ','<svg fill="currentColor" ',t,count=1)
    t=open(f'{REPO}/{at}',encoding='utf-8').read()
    return re.sub(r'\s*class="[^"]*"','',re.search(r'<svg.*?</svg>',t,re.S).group(0)).strip()
def no_emoji(s):
    return ''.join(f'''<tr data-kind="{k}"><td class="n"></td><td class="sym memo">絵文字なし</td>
<td><div class="mean">{html.escape(mean)}</div>{f'<div class="memo">{html.escape(memo)}</div>' if memo else ''}</td>
<td class="cnt">—</td><td><span class="kind {k}">{KIND[k][0]}</span></td><td><div class="cands"><figure class="cand">{drawn(n)}<figcaption>{html.escape(n)+"<br>" if ":" not in n else ""}<i>{html.escape(code)}</i></figcaption></figure></div></td></tr>''' for a,mean,k,n,code,memo in NO_EMOJI if a==s)
assert {r[0] for r in NO_EMOJI}<={r[0] for r in M}
rows=[]
for i,(s,mean,k,ls,memo,*rest) in enumerate(sorted(M,key=lambda r:-d.get(r[0],(0,))[0]),1):
    cnt,files,cx=d.get(s,(0,[],[]))
    lab=rest[0] if rest and rest[0] else None
    sem=rest[1] if len(rest)>1 else []
    sem=sem*len(ls) if len(sem)==1 else sem
    if len(sem)>len(ls): sem=sem[:len(ls)-1]+[' / ICON.'.join(sem[len(ls)-1:])]
    many=len(ls)>1 and not lab
    dup=lambda n: any(n in r[3] for r in M if r[0]!=s)
    cands=''.join(f'<figure class="cand{" first" if j==0 and many else ""}">{svg(n)}<figcaption>{"<b>"+"ABC"[j]+"</b> " if many else ""}{"<b>"+html.escape(lab[j])+"</b><br>" if lab else ""}{html.escape(n)}{"<br>(重なり可)" if dup(n) else ""}{"<br><i>ICON."+html.escape(sem[j])+"</i>" if sem else ""}</figcaption></figure>' for j,n in enumerate(ls))
    det=''.join(f'<li><code>{html.escape(x)}</code></li>' for x in cx)
    kl,kc=KIND[k]
    rows.append(f'''<tr data-kind="{kc}"{' data-many="1"' if many else ''}><td class="n">{i}</td><td class="sym">{html.escape(s)}</td>
<td><div class="mean">{html.escape(mean)}</div>{f'<div class="memo">{html.escape(memo)}</div>' if memo else ''}
<details><summary>{len(files)} ファイル: {html.escape(', '.join(files))}</summary><ul>{det}</ul></details></td>
<td class="cnt">{cnt}</td><td><span class="kind {kc}">{kl}</span>{'<span class="kind many">迷う</span>' if many else ''}</td><td><div class="cands">{cands or '<span class="memo">—</span>'}</div></td></tr>'''+no_emoji(s))
nk=collections.Counter(r[2] for r in M+NO_EMOJI)
nmany=sum(len(r[3])>1 and not (len(r)>5 and r[5]) for r in M)
page=f'''<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>絵文字と Lucide の対応表</title>
<style>
:root{{color-scheme:light dark;--fg:#0a0a0a;--muted:#737373;--bg:#fff;--line:#e5e5e5;--soft:#f5f5f5;--acc:#2563eb}}
@media (prefers-color-scheme:dark){{:root{{--fg:#fafafa;--muted:#a3a3a3;--bg:#0a0a0a;--line:#262626;--soft:#171717;--acc:#60a5fa}}}}
*{{box-sizing:border-box}}
body{{margin:0;font:14px/1.6 system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif;color:var(--fg);background:var(--bg)}}
main{{max-width:1100px;margin:0 auto;padding:24px 16px 64px}}
h1{{font-size:24px;font-weight:700;letter-spacing:-.01em;margin:0 0 8px}}
p{{margin:0 0 8px;color:var(--muted)}}
.bar{{position:sticky;top:0;background:var(--bg);padding:8px 0;border-bottom:1px solid var(--line);display:flex;gap:8px;flex-wrap:wrap;z-index:1}}
.bar button{{font:inherit;border:1px solid var(--line);background:var(--bg);color:var(--fg);border-radius:6px;padding:4px 10px;cursor:pointer}}
.bar button[aria-pressed=true]{{background:var(--fg);color:var(--bg);border-color:var(--fg)}}
table{{width:100%;border-collapse:collapse;margin-top:8px}}
th,td{{text-align:left;vertical-align:top;padding:8px;border-bottom:1px solid var(--line)}}
th{{white-space:nowrap;font-weight:600;font-size:12px;color:var(--muted);position:sticky;top:45px;background:var(--bg)}}
.n,.cnt{{color:var(--muted);font-variant-numeric:tabular-nums;text-align:right;width:1%}}
.sym{{font-size:24px;line-height:1.2;width:1%;text-align:center}}
.sym.memo{{font-size:11px;white-space:nowrap}}
.mean{{font-weight:500}}
.memo{{color:var(--muted);font-size:12px}}
details summary{{color:var(--muted);font-size:12px;cursor:pointer}}
details ul{{margin:4px 0 0;padding-left:16px;font-size:11px}}
details code{{white-space:pre-wrap;word-break:break-all}}
.kind{{font-size:12px;border-radius:9999px;padding:1px 8px;white-space:nowrap;border:1px solid var(--line)}}
.kind.op{{background:var(--fg);color:var(--bg);border-color:var(--fg)}}
.kind.text{{color:var(--muted)}}
.kind.many{{margin-left:4px;color:var(--acc);border-color:var(--acc)}}
.cand b{{color:var(--acc)}}
.cand i{{font-style:normal;color:var(--fg)}}
.cands{{display:flex;gap:12px;flex-wrap:wrap}}
.cand{{margin:0;display:flex;flex-direction:column;align-items:center;gap:2px;min-width:72px}}
.cand svg{{width:24px;height:24px;padding:6px;box-sizing:content-box;border-radius:6px;background:var(--soft)}}
.cand .txt{{height:36px;min-width:36px;padding:0 6px;display:flex;align-items:center;justify-content:center;font-size:20px;border-radius:6px;background:var(--soft)}}
.cand.first svg{{outline:2px solid var(--acc)}}
.cand figcaption{{font:11px ui-monospace,monospace;color:var(--muted)}}
tr.hide{{display:none}}
footer{{margin-top:24px;font-size:12px;color:var(--muted)}}
</style></head><body><main>
<h1>絵文字と Lucide の対応表</h1>
<p>画面(static/*.js・index.html・i18n.js)で使っている絵文字・記号 {len(M)} 種と、元の絵文字が無い印 {len(NO_EMOJI)} 種の、Lucide のアイコンです。<b>一対一</b>: 同じアイコンが2つの行に出ることはありません(利用者が許した ■⏹ の circle-stop、🧑‍🤝‍🧑🤝 の users、🏠🏡 の house だけ「重なり可」)。利用者の答え(12/16)を入れた<b>確定版</b>です。<i>ICON.名前</i> は画面のコードが呼ぶ意味の名前(同じアイコンでも意味ごとに別の名前)。</p>
<p>回数は、コメントと i18n の英語・中国語の行を除いた出現の数(日本語の文の中に出てくるものも含む)。分類: <b>操作</b>=押す物(ボタン・メニューの項目)、<b>印</b>=状態・意味を示す物、<b>字</b>=文の中の矢印やキーの名など、字のままでもよい物。利用者が枝に付けた絵文字(データの側)は対象外。</p>
<p>置き換える範囲は全部(利用者 12/16)。このページは1つのファイルで完結しています(SVG・見た目・スクリプトとも中に)。</p>
<div class="bar" role="toolbar">
<button type="button" data-f="all" aria-pressed="true">全部 {len(M)+len(NO_EMOJI)}</button>
<button type="button" data-f="op" aria-pressed="false">操作 {nk["op"]}</button>
<button type="button" data-f="mark" aria-pressed="false">印 {nk["mark"]}</button>
<button type="button" data-f="text" aria-pressed="false">字 {nk["text"]}</button>
<button type="button" data-f="many" aria-pressed="false">迷う {nmany}</button>
</div>
<table><thead><tr><th>#</th><th>今</th><th>意味・使っている所</th><th>回数</th><th>分類</th><th>Lucide の候補</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<footer>アイコン: Lucide v{VER}(lucide-static、ISC License, Copyright (c) Lucide Icons and Contributors)。この表の SVG はその icons/ から写したもの。bee-side は Lucide にないので、同じ描き方で自作したもの。</footer>
</main>
<script>
document.querySelector(".bar").addEventListener("click", (e) => {{
  const b = e.target.closest("button"); if (!b) return;
  for (const x of document.querySelectorAll(".bar button")) x.setAttribute("aria-pressed", String(x === b));
  for (const tr of document.querySelectorAll("tbody tr")) tr.classList.toggle("hide", b.dataset.f === "many" ? !tr.dataset.many : b.dataset.f !== "all" && tr.dataset.kind !== b.dataset.f);
}});
</script></body></html>
'''
open(REPO+'/static/icons.html','w').write(page)
print(len(page), nk)
