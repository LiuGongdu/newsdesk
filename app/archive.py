import hashlib, json, os, re, secrets, shutil, sqlite3, threading
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
from bs4 import BeautifulSoup

def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')

def dump(obj):
    return json.dumps(obj,ensure_ascii=False)

def write(p, text):
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_name('.'+p.name+'.tmp')
    with tmp.open('w',encoding='utf8') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(p)

def read(p,default=None):
    return json.loads(p.read_text('utf8')) if p.exists() else default

def parse(raw):
    try:
        html=raw.decode('utf-8-sig')
    except UnicodeError:
        html=raw.decode('gb18030','replace')
    soup=BeautifulSoup(html,'html.parser')
    def meta(keys):
        for key in keys.split():
            node=soup.find('meta',property=key) or soup.find('meta',attrs={'name':key})
            if node and node.get('content'):
                return node['content'].strip()
        return ''
    link=soup.select_one('link[rel=canonical]')
    match=re.search(r'saved from url=\(\d+\)(https?://[^\s>]+)',html[:3000],re.I)
    url=meta('og:url') or (link and link.get('href')) or (match and match[1]) or ''
    title=soup.find('h1') or soup.title
    title=meta('og:title') or (title.get_text(strip=True) if title else '')
    source=meta('og:site_name source application-name') or (url.split('/')[2] if url.startswith(('https://','http://')) else '')
    stamp=soup.find('time')
    stamp=meta('article:published_time publishdate pubdate date PubDate') or (stamp and (stamp.get('datetime') or stamp.get_text(strip=True))) or ''
    for e in soup.select('script,style,iframe,nav,aside,footer,noscript,form,svg,template,head'):
        e.decompose()
    root=soup.select_one('article,.article-content,#content,.article_content,.TRS_Editor,[itemprop=articleBody],main') or soup.body or soup
    for e in root.select('br'):
        e.replace_with('\n')
    for e in root.select('p,div,li,h1,h2,h3,section,tr'):
        e.insert_before('\n')
        e.insert_after('\n')
    text='\n'.join(line.strip() for line in root.get_text().splitlines() if line.strip())
    date=re.search(r'(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})',stamp or text[:300])
    published='%s-%02d-%02d'%(date[1],int(date[2]),int(date[3])) if date else ''
    return dict(title=title,source=source,url=url,published=published,body=text)

def safe(root,p):
    p=p.absolute()
    if not p.is_relative_to(root) or not p.resolve().is_relative_to(root) or '..' in p.parts:
        raise ValueError('文件超出资料目录')
    while p!=root:
        if p.is_symlink() or p.is_junction():
            raise ValueError('不支持链接目录')
        p=p.parent

class Library:
    def __init__(self,root):
        self.root=root.resolve()
        self.lock=threading.RLock()
        self.news,self.notes,self.bin,self.cfg,self.cache=[self.root/n for n in ('新闻原文','新闻批注','回收站','配置','缓存')]
        for p in (self.news,self.notes,self.bin,self.cfg,self.cache):
            safe(self.root,p)
            p.mkdir(exist_ok=True)
        self.sites=self.cfg/'网站导航.json'
        self.tags=self.cfg/'标签配置.json'
        for p in (self.sites,self.tags):
            if not p.exists():
                write(p,(Path(__file__).parent/p.name).read_text('utf8'))
        self.rows={}
        for f in [*self.notes.glob('N*.json'),*self.bin.glob('N*/N*.json')]:
            r=read(f)
            if not re.fullmatch('N[a-f0-9]{16}',r['id']) or f.stem!=r['id']:
                raise ValueError('无效批注编号')
            self.rows[r['id']]=r
        self.scan(force=True)

    def save(self,r):
        p=(self.bin/r['id'] if r.get('deleted') else self.notes)/(r['id']+'.json')
        write(p,json.dumps(r,ensure_ascii=False,indent=2))
        self.rows[r['id']]=r

    def catalog(self):
        items=[{k:v for k,v in r.items() if k not in ('body','notes','draft')} for r in self.rows.values()]
        write(self.root/'新闻目录.jsonl',''.join(dump(dict(r,annotation='新闻批注/'+r['id']+'.json'))+'\n' for r in items if not r.get('deleted')))

    def index(self):
        self.catalog()
        with closing(sqlite3.connect(self.cache/'search.sqlite3')) as db, db:
            db.execute('PRAGMA secure_delete=ON')
            db.execute('CREATE TABLE IF NOT EXISTS docs(id TEXT PRIMARY KEY,text TEXT)')
            db.execute('DELETE FROM docs')
            db.executemany('INSERT INTO docs VALUES (?,?)',[(r['id'],' '.join([r['title'],r['source'],r['body'],r['url'],dump(r['tags']),dump(r['notes']),dump(r['effects']),r['custom']]).casefold()) for r in self.rows.values() if not r.get('deleted')])

    def scan(self,force=False):
        changed=force
        active=[r for r in self.rows.values() if not r.get('deleted')]
        paths={r['file']:r for r in active}
        files={}
        for p in self.news.rglob('*'):
            if p.suffix.lower() not in ('.html','.htm') or not p.is_file() or any(x.lower().endswith(('_files','.files','_文件')) for x in p.relative_to(self.news).parts[:-1]):
                continue
            safe(self.news,p)
            files[p.relative_to(self.root).as_posix()]=p
        for r in active:
            missing=r['file'] not in files
            if missing!=r.get('missing',False):
                changed=True
                r['missing']=missing
                self.save(r)
        for name,p in files.items():
            st=p.stat()
            sig=[st.st_size,st.st_mtime_ns]
            r=paths.get(name)
            if r and r.get('sig')==sig:
                continue
            changed=True
            raw=p.read_bytes()
            digest=hashlib.sha256(raw).hexdigest()
            if not r:
                candidates=[a for a in active if a.get('missing') and a['hash']==digest]
                if len(candidates)==1:
                    r=candidates[0]
                else:
                    r=dict(id='N'+secrets.token_hex(8),saved=now(),tags={},effects=[],custom='',notes=[],links=[],read=False,star=False,rev=0)
            if r.get('hash')!=digest:
                try:
                    data=parse(raw)
                except Exception:
                    data=dict(title='',source='',url='',published='',body='')
                if 'hash' in r:
                    r['changed']=True
                for k,v in data.items():
                    if k not in r.get('manual',[]):
                        r[k]=v
                r['title']=r['title'] or p.stem
            r.update(file=name,sig=sig,hash=digest,missing=False,rev=r['rev']+1)
            self.save(r)
        if changed or not (self.cache/"search.sqlite3").exists() or not (self.root/"新闻目录.jsonl").exists():
            self.index()

    def path(self,r):
        p=self.root/r['file']
        safe(self.bin/r['id'] if r.get('deleted') else self.news,p)
        return p

    def transfer(self,r,restore):
        key=r['id']
        folder=self.bin/key
        safe(self.bin,folder)
        src=self.path(r)
        if src.is_file() and hashlib.sha256(src.read_bytes()).hexdigest()!=r['hash']:
            raise ValueError('网页已变化，请重新扫描后再操作')
        if not src.is_file():
            raise ValueError('找不到原文，请先恢复文件并重新扫描')
        dest=self.root/r['original'] if restore else folder/'原文'/src.name
        safe(self.news if restore else self.bin,dest)
        pairs=[(src,dest)]
        for suffix in ('_files','.files','_文件'):
            resource=src.with_name(src.stem+suffix)
            if resource.is_dir():
                safe(src.parent,resource)
                for child in resource.rglob('*'):
                    safe(resource,child)
                if any(self.path(a).parent==src.parent and self.path(a).stem==src.stem and a['id']!=key for a in self.rows.values()):
                    raise ValueError('同名网页共享资源目录，请先区分文件名')
                pairs.append((resource,dest.parent/resource.name))
        if any(b.exists() for _,b in pairs):
            raise ValueError('目标已有同名文件，请先移开后重试')
        old=(folder if restore else self.notes)/(key+'.json')
        dest.parent.mkdir(parents=True,exist_ok=True)
        moved=[]
        updated=dict(r,file=dest.relative_to(self.root).as_posix(),rev=r['rev']+1)
        if restore:
            updated.pop('deleted')
            updated.pop('original')
        else:
            updated.update(deleted=now(),original=r['file'])
        try:
            for a,b in pairs:
                a.rename(b)
                moved.append((a,b))
            self.save(updated)
        except Exception:
            for a,b in reversed(moved):
                b.rename(a)
            raise
        old.unlink()
        if restore:
            for p in (src.parent,folder):
                if not any(p.iterdir()):
                    p.rmdir()

    def purge(self,key):
        if not self.rows[key].get('deleted'):
            raise ValueError('只能永久删除回收站内的新闻')
        folder=self.bin/key
        safe(self.bin,folder)
        for child in folder.rglob('*'):
            safe(folder,child)
        shutil.rmtree(folder)
        del self.rows[key]
        for r in self.rows.values():
            if key in r['links']:
                r['links'].remove(key)
                r['rev']+=1
                self.save(r)

    def execute(self,d):
        with self.lock:
            a=d['action']
            if a=='folder':
                os.startfile(str(self.news))
                return {}
            if a=='search':
                with closing(sqlite3.connect(self.cache/'search.sqlite3')) as db:
                    return dict(ids=[x[0] for x in db.execute('SELECT id FROM docs WHERE instr(text,?)',(d['q'].casefold(),))])
            if a=='scan':
                self.scan()
            elif a in ('sites','tags'):
                write(getattr(self,a),json.dumps(d['value'],ensure_ascii=False,indent=2))
            elif a=='empty':
                for key in d['ids']:
                    self.purge(key)
                self.index()
            elif a!='list':
                r=self.rows[d['id']]
                if a=='get':
                    return r
                if a=='open':
                    os.startfile(str(self.path(r)))
                    return {}
                if d['rev']!=r['rev']:
                    raise ValueError('资料已变动，请刷新再编辑')
                if a=='purge':
                    self.purge(r['id'])
                elif a in ('restore','trash') and bool(r.get('deleted'))==(a=='restore'):
                    self.transfer(r,a=='restore')
                elif a=='update' and not r.get('deleted'):
                    patch=d['patch']
                    if set(patch)-set('title source url published body tags custom effects read star notes links draft'.split()):
                        raise ValueError('无效修改')
                    manual=set(r.get('manual',[]))|({'title','source','url','published','body'}&patch.keys())
                    self.save(dict(r,**patch,manual=sorted(manual),rev=r['rev']+1))
                    if set(patch)<={'draft','read','star'}:
                        if set(patch)!={'draft'}:
                            self.catalog()
                        return self.rows[r['id']]
                    self.index()
                    return self.rows[r['id']]
                else:
                    raise ValueError('操作无效')
                self.index()
            rows=[{k:v for k,v in r.items() if k!='body'}|dict(short=len(r['body'])<80) for r in self.rows.values()]
            return dict(rows=rows,sites=read(self.sites),tags=read(self.tags),today=now()[:10])
