import argparse, json, re, time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup

BASE = 'https://inthiswork.com'
CATEGORIES = {'it':'IT·개발', 'data':'데이터분석', 'design':'디자인', 'pm':'PM·서비스기획'}
UA = 'CourseRecommendationResearch/1.0'

def parse_detail(page):
    candidates = page.select('.fusion-content-tb')
    content = max(candidates, key=lambda x: len(x.get_text(strip=True)), default=None)
    fields = {'responsibilities': [], 'qualifications': [], 'preferred': []}
    sections = {}
    if content is None:
        return {'raw_text': '', 'sections': sections, **fields, 'needs_review': True}
    def clean(t):
        return t.replace('\ufeff','').replace('\u200b','').strip()
    current = '기타'
    for el in content.select('h1,h2,h3,h4,h5,h6,p,li'):
        if any(parent.name in ('p','li') for parent in el.parents if parent is not content and content in parent.parents):
            continue
        t = clean(el.get_text(' ',strip=True))
        if not t: continue
        if el.name.startswith('h'):
            current = t
            sections.setdefault(current, [])
        else:
            sections.setdefault(current, []).append(t)
    for heading, items in sections.items():
        key = re.sub(r'\s+', '', heading)
        if any(k in key for k in ('담당업무','주요업무','직무내용','주요역할')):
            fields['responsibilities'].extend(items)
        elif any(k in key for k in ('우대','preferred')):
            fields['preferred'].extend(items)
        elif any(k in key for k in ('자격','요구사항','필수요건','지원요건','qualification')):
            fields['qualifications'].extend(items)
    raw = clean(content.get_text('\n',strip=True))
    return {'raw_text': raw, 'sections': sections, **fields, 'needs_review': not bool(raw and fields['responsibilities'] and fields['qualifications'])}

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--limit', type=int, default=5, help='maximum posts per category')
    p.add_argument('--delay', type=float, default=5)
    p.add_argument('--output', default='inthiswork_jobs_v2.json')
    p.add_argument('--permission-confirmed', action='store_true', help='confirm site terms and permission for intended use')
    args = p.parse_args()
    if not args.permission_confirmed:
        p.error('Confirm site collection and reuse permission before running.')
    s = requests.Session(); s.headers['User-Agent'] = UA
    r = s.get(BASE+'/robots.txt', timeout=20)
    r.raise_for_status()
    if '<html' in r.text.lower(): raise SystemExit('robots.txt could not be verified')
    robots = RobotFileParser(); robots.parse(r.text.splitlines())
    delay = max(5, args.delay, robots.crawl_delay(UA) or robots.crawl_delay('*') or 0)
    rows = []
    def fetch(url):
        if not robots.can_fetch(UA, url): raise PermissionError('robots.txt disallows '+url)
        time.sleep(delay)
        res = s.get(url, timeout=30)
        if res.status_code in (403,429): raise RuntimeError(f'HTTP {res.status_code}: stop collection')
        res.raise_for_status()
        return BeautifulSoup(res.content,'html.parser')
    def save():
        with open(args.output,'w',encoding='utf-8') as f: json.dump(rows,f,ensure_ascii=False,indent=2)
    try:
        for path, category in CATEGORIES.items():
            soup = fetch(BASE+'/'+path)
            links = {}
            for h in soup.select('h2,h3,h4'):
                a = h.find('a',href=True) or h.find_parent('a',href=True)
                if not a: continue
                url = urljoin(BASE,a['href']); u = urlsplit(url)
                if u.netloc != 'inthiswork.com' or not re.fullmatch(r'/archives/\d+/?',u.path): continue
                title = h.get_text(' ',strip=True)
                if '｜' not in title and '|' not in title: continue
                links.setdefault(BASE+u.path.rstrip('/'),title)
            for url, title in list(links.items())[:max(0,args.limit)]:
                page = fetch(url)
                h = page.find('h1')
                title = h.get_text(' ',strip=True) if h else title
                parts = re.split(r'[｜|]',title,maxsplit=1)
                detail = parse_detail(page)
                rows.append({'job_id':url.rsplit('/',1)[-1], 'company':parts[0].strip() if len(parts)>1 else None, 'title':parts[-1].strip(), 'category':category,'source':'인디스워크','url':url,**detail})
                save(); print(category,title,flush=True)
    finally: save()

if __name__=='__main__': main()
