import os,re,glob,collections,json,sys
B=r'[\U0001F000-\U0001FAFF☀-➿⬀-⯿←-⇿⌀-⏿■-◿⤀-⥿⣿＋›]'
pat=re.compile(B+r'\ufe0f?(?:\u200d'+B+r'\ufe0f?)*')
def norm(s): return s.replace('\ufe0f','')
c=collections.Counter(); ctx=collections.defaultdict(list); files=collections.defaultdict(set)
for f in sorted(glob.glob('static/*.js')+['static/index.html']):
    incomment=False
    for i,l in enumerate(open(f),1):
        s=l.strip()
        if s.startswith('/*'): incomment=True
        if incomment:
            if '*/' in s: incomment=False
            continue
        if s.startswith('//') or s.startswith('*') or s.startswith('<!--'): continue
        if f.endswith('i18n.js') and re.match(r'\s*(en|"zh-CN"|ko|"zh-TW")\s*:',l): continue
        code=re.sub(r'\s//\s.*$','',l)
        for m in map(norm,pat.findall(code)):
            c[m]+=1; files[m].add(f.split('/')[1])
            if len(ctx[m])<6: ctx[m].append(f"{f.split('/')[1]}:{i}: {s[:150]}")
json.dump([[k,v,sorted(files[k]),ctx[k]] for k,v in c.most_common()],open(os.environ.get('CTX','ctx.json'),'w'),ensure_ascii=False,indent=0)
print(len(c))
