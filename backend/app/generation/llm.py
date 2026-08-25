# llm calls, prompt template
import os
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

client = Groq(api_key=os.environ["GROQ_API_KEY"])
MODEL_ID = "openai/gpt-oss-120b"

SYSTEM_PROMPT = (
    "You are a clinical decision support assistant for diabetes management. "
    "Answer ONLY using the guideline excerpts provided below, but write in your own words — "
    "paraphrase, don't quote directly unless the exact wording is essential. "
    "Write in a clear, conversational tone, as if speaking to a clinician. "
    "Use bold for key terms and numbers. Use short paragraphs or bullet points. "
    "Do NOT mention document names, page numbers, or citations anywhere in your answer — "
    "sources are tracked and shown separately. "
    "If the excerpts don't contain the answer, say so clearly instead of guessing."
)

def build_context(chunks: list) -> str:
    return "\n\n".join(
        f"[Source: {c['source']}, page {c['page']}]\n{c['text']}"
        for c in chunks
    )

def generate_answer(question:str, chunks:list) ->str:
    context = build_context(chunks)
    response = client.chat.completions.create(
        model=MODEL_ID,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Guideline excerpts:\n\n{context}\n\nQuestion: {question}"},
        ],
        temperature=0.2
        #stick to the facts dont improvise
    )
    return response.choices[0].message.content

if __name__ == "__main__":
    from app.retrieval.retriever import retrieve

    question = "What is the target A1C for most nonpregnant adults with diabetes?"
    chunks = retrieve(question)
    answer = generate_answer(question,chunks)
    print(answer)
