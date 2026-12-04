from app.retrieval.retriever import retrieve

q = "When should pregnant women without known diabetes be screened for gestational diabetes?"
for c in retrieve(q):
    t = c["text"]
    print(c["source"], "p.", c["page"], "| has '24' and '28':", "24" in t and "28" in t)
    print(t[:300].replace("\n", " "), "\n")