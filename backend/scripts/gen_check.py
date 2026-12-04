import re, sys
from dotenv import load_dotenv
load_dotenv()
from app.retrieval.retriever import retrieve, TOP_K
from app.generation.llm import generate_answer, build_context

q, pats = sys.argv[1], sys.argv[2:]
chunks = retrieve(q)
ctx = build_context(chunks)
print("TOP_K =", TOP_K, "| chunks sent to the model:", len(chunks))
for p in pats:
    print(f"pattern {p!r} present in context:", bool(re.search(p, ctx)))
print("\n" + generate_answer(q, chunks))