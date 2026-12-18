from dotenv import load_dotenv
load_dotenv()
import app.retrieval.query_rewrite as q
from app.generation.llm_client import make_client, chat
try:
    r = chat(make_client(), model=q.REWRITE_MODEL, temperature=0,
             messages=[{"role": "system", "content": q.REWRITE_PROMPT},
                       {"role": "user", "content": "What are the A1C thresholds for diagnosing diabetes?"}],
             response_format={"type": "json_object"})
    print(r.choices[0].message.content)
except Exception as e:
    print(type(e).__name__, e)