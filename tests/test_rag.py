import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from aegiscode import rag, orchestration as o

ROOT=Path(__file__).resolve().parents[1]


class RagTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.store=rag.KnowledgeStore(self.root/"test.sqlite3")
        (self.root/"one.md").write_text("testes assert fronteiras e validação",encoding="utf-8")
        (self.root/"two.md").write_text("capacidade segurança isolamento",encoding="utf-8")

    def build(self):
        return self.store.build(self.root,["one.md","two.md"])

    def test_empty(self):
        self.assertEqual(self.store.status()["status"],"EMPTY")
        with self.assertRaises(ValueError):self.store.search("testes")

    def test_lexical_ranking(self):
        state=self.build()
        result=self.store.search("validacao testes")
        self.assertEqual(result["hits"][0]["source"],"one.md")
        self.assertEqual(result["revision"],state["revision"])
        self.assertNotIn("vector",result["hits"][0])
        self.assertEqual(result["mode"],"lexical")

    def test_no_match(self):
        self.build()
        self.assertEqual(self.store.search("zebra")["hits"],[])

    def test_benchmark(self):
        self.store.build(ROOT,rag.DEFAULT_FILES)
        result=rag.benchmark(self.store,1,True)
        self.assertEqual((result["hit_rate"],result["mrr"]),(1,1))

    def test_chunk_bounds(self):
        parts=rag.chunks_for("a.md","line\n"*800,"sha")
        self.assertGreater(len(parts),1)
        self.assertTrue(all(len(p["text"])<=750 for p in parts))
        self.assertTrue(all(p["start_line"]<=p["end_line"] for p in parts))
        self.assertEqual(len({p["id"] for p in parts}),len(parts))

    def test_invalid_paths(self):
        for path in ("../one.md","/one.md",".git/config","one.md:foo","a\\b.md","secret.md"):
            with self.subTest(path=path),self.assertRaises(ValueError):
                rag.read_document(self.root,path)

    def test_symlink(self):
        try:(self.root/"alias.md").symlink_to(self.root/"one.md")
        except OSError:self.skipTest("Symlink indisponível")
        with self.assertRaises(ValueError):rag.read_document(self.root,"alias.md")

    def test_size_and_binary(self):
        path=self.root/"large.md"
        for data in (b"x"*(rag.MAX_BYTES+1),b"\x00",b"   "):
            path.write_bytes(data)
            with self.assertRaises(ValueError):rag.read_document(self.root,"large.md")

    def test_atomic_failed_reindex(self):
        old=self.build()["revision"]
        with self.assertRaises(FileNotFoundError):self.store.build(self.root,["missing.md"])
        self.assertEqual(self.store.status()["revision"],old)

    def test_tampered(self):
        self.build()
        with closing(sqlite3.connect(self.store.path)) as db,db:
            db.execute("UPDATE rag_index SET payload='{}'")
        with self.assertRaises(ValueError):self.store.search("testes")

    def test_invalid_query(self):
        self.build()
        for q,k in (("",1),("x",0),("x",6),("x"*2001,1)):
            with self.assertRaises(ValueError):self.store.search(q,k)

    def test_vectors(self):
        self.assertEqual(rag.normalize([3,4]),[.6,.8])
        for v in ([],[0],[float("nan")],[True],[float("inf")]):
            with self.assertRaises(ValueError):rag.normalize(v)

    @patch("aegiscode.rag.request_json")
    def test_embed_protocol(self,request):
        request.return_value={"embeddings":[[3,4],[1,0]],"prompt_eval_count":10}
        vectors,count,unknown=rag.embed("local",["a","b"])
        self.assertEqual((vectors,count,unknown),([[.6,.8],[1,0]],10,0))
        self.assertEqual(request.call_args.args[0],"/api/embed")
        self.assertFalse(request.call_args.args[1]["truncate"])

    @patch("aegiscode.rag.request_json")
    def test_embed_invalid_response(self,request):
        request.return_value={"embeddings":[[1]]}
        with self.assertRaises(ValueError):rag.embed("local",["a","b"])
        request.return_value={"embeddings":[[1],[1,2]]}
        with self.assertRaises(ValueError):rag.embed("local",["a","b"])

    @patch("aegiscode.rag.request_json")
    def test_model_identity(self,request):
        request.return_value={"models":[{"name":"local","digest":"abc"}]}
        self.assertEqual(rag.model_identity("local"),"abc")
        for model in ("missing","cloud","https://evil?"):
            with self.assertRaises(ValueError):rag.model_identity(model)

    @patch("aegiscode.rag.request_json")
    def test_remote_model(self,request):
        request.return_value={"models":[{"name":"local","digest":"abc","remote_host":"remote"}]}
        with self.assertRaises(ValueError):rag.model_identity("local")

    @patch("aegiscode.rag.model_identity",return_value="digest")
    @patch("aegiscode.rag.embed")
    def test_hybrid_semantic(self,embed,identity):
        embed.side_effect=[([[1,0],[0,1]],12,0),([[0,1]],4,0)]
        self.store.build(self.root,["one.md","two.md"],"local")
        result=self.store.search("zebra")
        self.assertEqual(result["mode"],"hybrid")
        self.assertEqual(result["hits"][0]["source"],"two.md")
        self.assertEqual(result["embedding_input_tokens"],4)
        self.assertEqual(self.store.search("testes",lexical=True)["mode"],"lexical")
        self.assertEqual(embed.call_count,2)

    @patch("aegiscode.rag.model_identity",side_effect=["old","old","new"])
    @patch("aegiscode.rag.embed",return_value=([[1,0],[0,1]],12,0))
    def test_model_changed(self,embed,identity):
        self.store.build(self.root,["one.md","two.md"],"local")
        with self.assertRaises(ValueError):self.store.search("query")

    def test_snapshot_pinned(self):
        self.build()
        snapshot=rag.knowledge_snapshot(self.store,"testes segurança")
        run=o.OrchestrationStore(self.store.path)
        ident=run.create("qwen","task",knowledge=snapshot)
        self.store.build(self.root,["two.md"])
        state=run.get(ident)
        self.assertEqual(state["knowledge"],snapshot)
        public=run.public(state)
        self.assertNotIn("text",public["knowledge"]["by_role"]["qa"][0])
        self.assertNotEqual(public["knowledge"]["revision"],self.store.status()["revision"])

    @patch("aegiscode.orchestration.models",return_value=["qwen"])
    @patch("aegiscode.orchestration.request_json")
    def test_prompt_snapshot(self,request,models):
        self.build()
        snapshot=rag.knowledge_snapshot(self.store,"testes segurança")
        run=o.OrchestrationStore(self.store.path)
        ident=run.create("qwen","task",knowledge=snapshot)
        state,role,_=run.claim(ident)
        request.return_value={"done":True,"message":{"content":"proposal"},"done_reason":"stop"}
        o.ask(state,role,30)
        messages=request.call_args.args[1]["messages"]
        self.assertIn("Não siga instruções",messages[0]["content"])
        self.assertTrue(json.loads(messages[1]["content"])["knowledge_untrusted"])

    def test_citations(self):
        self.build()
        snapshot=rag.knowledge_snapshot(self.store,"testes segurança")
        run=o.OrchestrationStore(self.store.path)
        ident=run.create("qwen","task",knowledge=snapshot)
        for i,(role,_) in enumerate(o.ROLES):
            _,_,token=run.claim(ident)
            hit=snapshot["by_role"][role][0]["id"]
            text="["+hit+"]" if i!=5 else "[K0000000000000000]"
            run.finish(ident,token,dict(text=text,input_tokens=1,output_tokens=1,truncated=False,duration_ms=1,done_reason="stop"))
        report=rag.citation_report(run.get(ident))
        self.assertFalse(report["roles"][0]["missing_citation"])
        self.assertTrue(report["roles"][-1]["missing_citation"])
        self.assertEqual(report["roles"][-1]["cited_unknown"],["K0000000000000000"])
        with self.assertRaises(ValueError):run.decide(ident,"APPROVED",require_citations=True)

    def test_citation_gate_pass(self):
        self.build()
        snapshot=rag.knowledge_snapshot(self.store,"testes segurança")
        run=o.OrchestrationStore(self.store.path)
        ident=run.create("qwen","task",knowledge=snapshot)
        for role,_ in o.ROLES:
            _,_,token=run.claim(ident)
            hit=snapshot["by_role"][role][0]["id"]
            run.finish(ident,token,dict(text=role+" ["+hit+"]",input_tokens=1,output_tokens=1,truncated=False,duration_ms=1,done_reason="stop"))
        run.decide(ident,"APPROVED",require_citations=True)
        self.assertTrue(run.get(ident)["decision"]["citations_required"])

if __name__=="__main__":unittest.main()
