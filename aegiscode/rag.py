"""Bounded, explicitly selected local knowledge index and retrieval snapshots."""
from collections import Counter
from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import time
import unicodedata

from .agents import request_json, MODEL
from .orchestration import canonical, digest, text_hash, ROLES, now

MAX_FILES = 20
MAX_BYTES = 65536
MAX_CHUNKS = 200
CHUNK = 750
OVERLAP = 100
DEFAULT_FILES = ("knowledge/blood-basics.md", "knowledge/quality.md", "knowledge/security.md")
ALLOWED_EXT = {".md", ".txt", ".blood", ".py"}
ROLE_HINTS = dict(planner="requisitos planejamento", blood_dev="Blood sintaxe funções",
                  qa="testes assert fronteiras", security="segurança capacidades isolamento",
                  reviewer="revisão critérios evidências", supervisor="síntese decisão validação")
BENCHMARK = (("needs fails capacidades", "knowledge/blood-basics.md"),
             ("testes assert casos fronteira", "knowledge/quality.md"),
             ("prompt injection segredos isolamento", "knowledge/security.md"))


def tokens(text):
    return re.findall(r"[a-z0-9_]+", "".join(c for c in unicodedata.normalize("NFKD",text.casefold())
                                                if not unicodedata.combining(c)))


def read_document(root, name):
    root = Path(root).resolve(strict=True)
    if not root.is_dir() or not isinstance(name,str) or not name or len(name)>240 or "\\" in name or ":" in name:
        raise ValueError("Caminho relativo inválido; use /")
    parts=name.split("/")
    if any(not part or part in (".","..") or part.startswith(".") for part in parts):
        raise ValueError("Caminho oculto ou traversal recusado")
    if any(re.search(r"(^|[-_.])(secret|secrets|credentials|password|token|private|env)([-_.]|$)",part,re.I) for part in parts):
        raise ValueError("Nome potencialmente sensível recusado")
    path=root
    for part in parts:
        path=path/part
        if path.is_symlink() or getattr(path,"is_junction",lambda:False)():
            raise ValueError("Links recusados")
    if not path.resolve(strict=True).is_relative_to(root) or not path.is_file() or path.suffix.lower() not in ALLOWED_EXT:
        raise ValueError("Arquivo fora do workspace ou extensão não permitida")
    with path.open("rb") as handle:
        raw=handle.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES or b"\x00" in raw:
        raise ValueError("Arquivo binário ou maior que 64 KiB")
    text=raw.decode("utf-8-sig")
    if not text.strip():
        raise ValueError("Documento vazio")
    return text,hashlib.sha256(raw).hexdigest()


def chunks_for(name,text,sha):
    out=[]
    for start in range(0,len(text),CHUNK-OVERLAP):
        end=min(len(text),start+CHUNK)
        excerpt=text[start:end]
        if excerpt.strip():
            out.append(dict(id="K"+digest([name,sha,start])[:16],source=name,
                            file_sha256=sha,start_line=text.count("\n",0,start)+1,
                            end_line=text.count("\n",0,max(start,end-1))+1,
                            text=excerpt,text_sha256=text_hash(excerpt)))
        if end==len(text):
            break
    return out


def model_identity(model):
    if not isinstance(model,str) or not MODEL.fullmatch(model) or "cloud" in model.casefold():
        raise ValueError("Modelo de embeddings local inválido")
    data=request_json("/api/tags",timeout=10)
    for item in data.get("models",[]):
        if isinstance(item,dict) and item.get("name")==model:
            sha=item.get("digest")
            if item.get("remote_host") or item.get("remote_model") or not isinstance(sha,str) or not sha:
                break
            return sha
    raise ValueError("Modelo local ausente ou sem digest; confira ollama list")


def normalize(vector):
    if not isinstance(vector,list) or not 1<=len(vector)<=4096 or any(type(v) not in (float,int) or not math.isfinite(v) or abs(v)>1e10 for v in vector):
        raise ValueError("Vetor inválido")
    norm=math.sqrt(sum(v*v for v in vector))
    if not norm:
        raise ValueError("Vetor nulo")
    return [v/norm for v in vector]


def embed(model, texts, timeout=120):
    vectors=[]
    usage=0
    unknown=0
    for i in range(0,len(texts),8):
        batch=texts[i:i+8]
        response=request_json("/api/embed",{"model":model,"input":batch,"truncate":False,"keep_alive":0},timeout=timeout)
        items=response.get("embeddings")
        if not isinstance(items,list) or len(items)!=len(batch):
            raise ValueError("Quantidade de embeddings inválida")
        vectors.extend(normalize(v) for v in items)
        count=response.get("prompt_eval_count")
        if type(count) is int and count>=0: usage+=count
        else: unknown+=1
    if len({len(v) for v in vectors})!=1:
        raise ValueError("Dimensões de embeddings inconsistentes")
    return vectors,usage,unknown


class KnowledgeStore:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS rag_index (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL, revision TEXT NOT NULL)")

    def load(self):
        with closing(sqlite3.connect(self.path)) as db:
            row=db.execute("SELECT payload,revision FROM rag_index WHERE id=1").fetchone()
        if not row:
            raise ValueError("Base vazia; execute rag index")
        data=json.loads(row[0])
        if digest(data)!=row[1]:
            raise ValueError("Índice alterado; reconstrua a base")
        return data,row[1]

    def status(self):
        with closing(sqlite3.connect(self.path)) as db:
            row=db.execute("SELECT id FROM rag_index WHERE id=1").fetchone()
        if not row: return {"status":"EMPTY","documents":[],"chunks":0}
        data,revision=self.load()
        return {"status":"READY","revision":revision,"created":data["created"],
                "documents":data["documents"],"chunks":len(data["chunks"]),"embedding_model":data["model"],
                "embedding_input_tokens":data["embedding_input_tokens"],
                "embedding_unknown_batches":data["embedding_unknown_batches"],
                "index_duration_ms":data["duration_ms"]}

    def build(self,root,files,model=None,timeout=120):
        if not 1<=len(files)<=MAX_FILES or len(set(files))!=len(files):
            raise ValueError("Selecione 1 a 20 arquivos distintos")
        start=time.monotonic()
        docs=[]; chunks=[]
        for name in sorted(files):
            text,sha=read_document(root,name)
            parts=chunks_for(name,text,sha)
            chunks.extend(parts)
            docs.append({"source":name,"sha256":sha,"chunks":len(parts)})
        if not 1<=len(chunks)<=MAX_CHUNKS:
            raise ValueError("Limite de 200 trechos excedido")
        identity=None; usage=0; unknown=0
        if model:
            identity=model_identity(model)
            vectors,usage,unknown=embed(model,[s["text"] for s in chunks],timeout)
            if model_identity(model)!=identity:
                raise ValueError("Modelo mudou durante a indexação")
            for chunk,vector in zip(chunks,vectors): chunk["vector"]=vector
        data=dict(created=now(),documents=docs,chunks=chunks,model=model,model_digest=identity,
                  embedding_input_tokens=usage,embedding_unknown_batches=unknown,
                  duration_ms=round((time.monotonic()-start)*1000))
        revision=digest(data)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("INSERT OR REPLACE INTO rag_index VALUES(1,?,?)",(canonical(data),revision))
        return self.status()

    def search_many(self,queries,k=3,lexical=False,timeout=120):
        if not 1<=len(queries)<=6 or any(not isinstance(q,str) or not q.strip() or len(q)>2000 for q in queries) or type(k) is not int or not 1<=k<=5:
            raise ValueError("Consulta inválida ou top-k fora de 1 a 5")
        start=time.monotonic()
        data,revision=self.load()
        vectors=[None]*len(queries); usage=unknown=0
        mode="lexical"
        if data["model"] and not lexical:
            if model_identity(data["model"])!=data["model_digest"]:
                raise ValueError("Digest do modelo mudou; reindexe")
            vectors,usage,unknown=embed(data["model"],queries,timeout)
            if model_identity(data["model"])!=data["model_digest"]:
                raise ValueError("Modelo mudou durante a consulta")
            mode="hybrid"
        results=[rank(data["chunks"],q,k,v) for q,v in zip(queries,vectors)]
        return {"revision":revision,"mode":mode,"queries":results,
                "duration_ms":round((time.monotonic()-start)*1000),
                "embedding_input_tokens":usage,"embedding_unknown_batches":unknown}

    def search(self,query,k=3,lexical=False,timeout=120):
        result=self.search_many([query],k,lexical,timeout)
        result["hits"]=result.pop("queries")[0]
        return result


def rank(chunks,query,k,vector=None):
    # BM25 for lexical ranking; reciprocal rank fusion with cosine when available.
    query_terms=set(tokens(query))
    counts=[Counter(tokens(c["text"])) for c in chunks]
    avg=sum(sum(c.values()) for c in counts)/len(counts) or 1
    scores={}
    for term in sorted(query_terms):
        df=sum(term in c for c in counts)
        idf=math.log(1+(len(chunks)-df+.5)/(df+.5))
        for i,c in enumerate(counts):
            f=c[term]
            if f: scores[i]=scores.get(i,0)+idf*f*2.2/(f+1.2*(.25+.75*sum(c.values())/avg))
    lexical_order=sorted(scores,key=lambda i:(-scores[i],chunks[i]["id"]))
    fused={i:1/(60+r) for r,i in enumerate(lexical_order,1)}
    if vector is not None:
        semantic={}
        for i,c in enumerate(chunks):
            if len(c.get("vector",[]))!=len(vector):
                raise ValueError("Dimensão do índice incompatível")
            similarity=sum(a*b for a,b in zip(c["vector"],vector))
            if similarity>0: semantic[i]=similarity
        for r,i in enumerate(sorted(semantic,key=lambda i:(-semantic[i],chunks[i]["id"])),1):
            fused[i]=fused.get(i,0)+1/(60+r)
    chosen=sorted(fused,key=lambda i:(-fused[i],chunks[i]["id"]))[:k]
    return [{**{key:val for key,val in chunks[i].items() if key!="vector"},
             "rank":r,"score":round(fused[i],8)} for r,i in enumerate(chosen,1)]


def knowledge_snapshot(store,task,lexical=False,timeout=120):
    roles=[r for r,_ in ROLES]
    result=store.search_many([task+" "+ROLE_HINTS[r] for r in roles],2,lexical,timeout)
    by_role={}
    for role,hits in zip(roles,result.pop("queries")):
        by_role[role]=[{**h,"text":h["text"][:500],"excerpt_truncated":len(h["text"])>500,"excerpt_sha256":text_hash(h["text"][:500])} for h in hits]
    return {**result,"by_role":by_role}


def public_knowledge(knowledge):
    return {**{k:v for k,v in knowledge.items() if k!="by_role"},
            "by_role":{role:[{k:v for k,v in hit.items() if k!="text"} for hit in hits]
                       for role,hits in knowledge["by_role"].items()}}


def citation_report(state):
    knowledge=state.get("knowledge")
    if not knowledge: return {"status":"NOT_USED"}
    rows=[]
    for step in state["steps"]:
        known={h["id"] for h in knowledge["by_role"][step["role"]]}
        cited=set(re.findall(r"\[(K[0-9a-f]{16})\]",step["text"]))
        rows.append({"role":step["role"],"retrieved":len(known),"cited_known":sorted(cited&known),
                     "cited_unknown":sorted(cited-known),"missing_citation":bool(known and not cited&known)})
    return {"status":"CHECKED","revision":knowledge["revision"],"roles":rows,"semantic_support":"NOT_EVALUATED"}


def benchmark(store,k=3,lexical=False):
    result=store.search_many([q for q,_ in BENCHMARK],k,lexical)
    rows=[]
    for (q,source),hits in zip(BENCHMARK,result.pop("queries")):
        ranks=[h["rank"] for h in hits if h["source"]==source]
        rows.append({"query":q,"expected_source":source,"rank":min(ranks) if ranks else None})
    return {**result,"k":k,"cases":rows,"hit_rate":sum(r["rank"] is not None for r in rows)/len(rows),
            "mrr":sum(1/r["rank"] if r["rank"] else 0 for r in rows)/len(rows)}
