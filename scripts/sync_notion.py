#!/usr/bin/env python3
"""Sync structured LeetCode Markdown files to a Notion data source."""
from __future__ import annotations
import argparse, os, re, sys, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import requests, yaml

ROOT = Path(__file__).resolve().parents[1]
API_BASE = "https://api.notion.com/v1"
NOTION_VERSION = "2025-09-03"
EXCLUDED = {"README.md", "TEMPLATE.md", "templete.md"}
TICK = chr(96)
FENCE = TICK * 3

def parse_markdown(path):
    raw = path.read_text(encoding="utf-8")
    if not raw.startswith("---\n"): raise ValueError("missing YAML front matter")
    end = raw.find("\n---\n", 4)
    if end < 0: raise ValueError("YAML front matter is not closed")
    metadata = yaml.safe_load(raw[4:end])
    if not isinstance(metadata, dict): raise ValueError("YAML front matter must be a mapping")
    return metadata, raw[end + 5:]

def plain_chunks(value, annotations=None):
    return [{"type":"text","text":{"content":value[i:i+2000]},"annotations":annotations or {}}
            for i in range(0,len(value),2000)]

def rich_text(value, annotations=None):
    result, pos = [], 0
    pattern = re.compile(r"(\*\*.*?\*\*|" + re.escape(TICK) + r"[^" + re.escape(TICK) + r"]+" + re.escape(TICK) + r"|\[[^\]]+\]\([^)]+\))")
    for m in pattern.finditer(value):
        if m.start() > pos: result.extend(plain_chunks(value[pos:m.start()], annotations))
        token = m.group(0)
        if token.startswith("**"):
            result.extend(plain_chunks(token[2:-2], {**(annotations or {}), "bold":True}))
        elif token.startswith(TICK):
            result.extend(plain_chunks(token[1:-1], {**(annotations or {}), "code":True}))
        else:
            link = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", token)
            if link:
                result.append({"type":"text","text":{"content":link.group(1),"link":{"url":link.group(2)}},
                               "annotations":annotations or {}})
        pos = m.end()
    if pos < len(value): result.extend(plain_chunks(value[pos:], annotations))
    return result or [{"type":"text","text":{"content":" "}}]

def make_block(kind, value, **extra):
    return {"object":"block","type":kind,kind:{"rich_text":rich_text(value),**extra}}

def markdown_to_blocks(markdown):
    lines, blocks, para = markdown.splitlines(), [], []
    in_code, code_lines, language = False, [], "plain text"
    def flush():
        if para:
            value = " ".join(x.strip() for x in para).strip()
            if value: blocks.append(make_block("paragraph", value))
            para.clear()
    i=0
    while i<len(lines):
        line=lines[i]
        if line.lstrip().startswith(FENCE) and not in_code:
            flush(); in_code=True; code_lines=[]
            language=line.strip()[len(FENCE):].strip().lower() or "plain text"
            if language in {"cpp","cxx"}: language="c++"
            if language in {"txt","text"}: language="plain text"
            i+=1; continue
        if in_code:
            if line.strip()==FENCE:
                blocks.append({"object":"block","type":"code","code":{
                    "rich_text":plain_chunks("\n".join(code_lines) or " "),"language":language}})
                in_code=False
            else: code_lines.append(line)
            i+=1; continue
        if not line.strip() or line.strip()=="---":
            flush(); i+=1; continue
        h=re.match(r"^(#{2,3})\s+(.+)$",line)
        if h:
            flush(); blocks.append(make_block("heading_2" if len(h.group(1))==2 else "heading_3",h.group(2).strip()))
            i+=1; continue
        if re.match(r"^#\s+",line):
            flush(); i+=1; continue
        bullet=re.match(r"^\s*[-*]\s+(.+)$",line)
        if bullet:
            flush(); blocks.append(make_block("bulleted_list_item",bullet.group(1).strip())); i+=1; continue
        numbered=re.match(r"^\s*\d+[.)]\s+(.+)$",line)
        if numbered:
            flush(); blocks.append(make_block("numbered_list_item",numbered.group(1).strip())); i+=1; continue
        para.append(line); i+=1
    if in_code: raise ValueError("unclosed fenced code block")
    flush()
    return blocks

class NotionClient:
    def __init__(self, token):
        self.session=requests.Session()
        self.session.headers.update({"Authorization":f"Bearer {token}","Notion-Version":NOTION_VERSION,
                                     "Content-Type":"application/json"})
    def request(self, method, endpoint, **kwargs):
        r=self.session.request(method,API_BASE+endpoint,timeout=30,**kwargs)
        if not r.ok:
            try: detail=r.json()
            except ValueError: detail=r.text[:1000]
            raise RuntimeError(f"Notion API {method} {endpoint} failed ({r.status_code}): {detail}")
        return {} if r.status_code==204 else r.json()
    def find_page(self, dsid, pid):
        r=self.request("POST",f"/data_sources/{dsid}/query",
                       json={"filter":{"property":"No.","number":{"equals":pid}},"page_size":10})
        rows=r.get("results",[])
        if len(rows)>1: raise RuntimeError(f"Notion contains {len(rows)} rows with No.={pid}; refusing to guess.")
        return rows[0] if rows else None
    def list_children(self,pid):
        items,cursor=[],None
        while True:
            params={"page_size":100}
            if cursor: params["start_cursor"]=cursor
            r=self.request("GET",f"/blocks/{pid}/children",params=params)
            items.extend(r.get("results",[]))
            if not r.get("has_more"): return items
            cursor=r.get("next_cursor")
    def replace_content(self,pid,blocks):
        # Replace page body only; database review properties remain untouched.
        for old in self.list_children(pid):
            self.request("DELETE",f"/blocks/{old['id']}")
            time.sleep(0.12)
        for start in range(0,len(blocks),100):
            self.request("PATCH",f"/blocks/{pid}/children",json={"children":blocks[start:start+100]})
            time.sleep(0.35)

def properties(meta, filename):
    slug,pid=meta["slug"],meta["problem_id"]
    return {
      "No.":{"number":pid},
      "Problem":{"title":[{"type":"text","text":{"content":meta["title"]}}]},
      "Difficulty":{"select":{"name":meta["difficulty"]}},
      "Official Topics":{"multi_select":[{"name":str(x)} for x in meta.get("official_topics",[])]},
      "Personal Tags":{"multi_select":[{"name":str(x)} for x in meta.get("personal_tags",[])]},
      "LeetCode link":{"url":f"https://leetcode.com/problems/{slug}/"},
      "GitHub Link":{"url":f"https://github.com/zhuguanxi/LeetCode/blob/main/{filename}"},
    }

def sync_one(client,dsid,path,dry_run):
    meta,md=parse_markdown(path)
    for key in ("problem_id","title","slug","difficulty"):
        if key not in meta: raise ValueError(f"{path.name}: missing metadata field {key}")
    pid=meta["problem_id"]
    if not isinstance(pid,int) or isinstance(pid,bool): raise ValueError(f"{path.name}: problem_id must be integer")
    if meta.get("platform")!="LeetCode": raise ValueError(f"{path.name}: platform must be LeetCode")
    blocks=markdown_to_blocks(md)
    existing=client.find_page(dsid,pid)
    print(f"{'UPDATE' if existing else 'CREATE'} #{pid} - {meta['title']} | {path.name} | {len(blocks)} body blocks")
    if dry_run:
        print("  DRY RUN: no Notion changes made."); return
    props=properties(meta,path.name)
    if existing:
        page_id=existing["id"]
        client.request("PATCH",f"/pages/{page_id}",json={"properties":props})
    else:
        # New problems enter the review queue three days after first sync.
        # Existing Notion-owned review fields are never overwritten on updates.
        first_review = (datetime.now(ZoneInfo("Asia/Taipei")).date() + timedelta(days=3)).isoformat()
        props.update({
            "Review": {"status": {"name": "Not started"}},
            "Next Review": {"date": {"start": first_review}},
            "連續成功次數": {"number": 0},
            "本次複習結果": {"select": None},
        })
        created=client.request("POST","/pages",json={
            "parent":{"type":"data_source_id","data_source_id":dsid},"properties":props})
        page_id=created["id"]
    client.replace_content(page_id,blocks)
    print(f"  Synced page: https://www.notion.so/{page_id.replace('-','')}")

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--problem-ids",default="")
    ap.add_argument("--dry-run",action="store_true")
    args=ap.parse_args()
    token,dsid=os.environ.get("NOTION_TOKEN"),os.environ.get("NOTION_DATA_SOURCE_ID")
    if not token or not dsid:
        print("ERROR: configure NOTION_TOKEN and NOTION_DATA_SOURCE_ID GitHub Actions secrets",file=sys.stderr)
        return 2
    wanted={int(x.strip()) for x in args.problem_ids.split(",") if x.strip()} if args.problem_ids else None
    selected=[]
    for p in sorted(ROOT.glob("*.md")):
        if p.name in EXCLUDED: continue
        try: meta,_=parse_markdown(p)
        except (ValueError,yaml.YAMLError): continue
        if wanted is None or meta.get("problem_id") in wanted: selected.append(p)
    found={parse_markdown(p)[0].get("problem_id") for p in selected}
    if wanted is not None and found!=wanted:
        raise ValueError(f"No Markdown file found for problem_id(s): {sorted(wanted-found)}")
    if not selected: print("No matching structured Markdown files found."); return 1
    client=NotionClient(token)
    for p in selected: sync_one(client,dsid,p,args.dry_run)
    print(f"Finished: {len(selected)} file(s).")
    return 0

if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}",file=sys.stderr); raise SystemExit(1)
