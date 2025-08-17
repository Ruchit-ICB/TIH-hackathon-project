
import os
from typing import List, Optional
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel


from functools import lru_cache

@lru_cache(maxsize=1)
def get_pipelines():
    from transformers import pipeline
    
    sentiment = pipeline("sentiment-analysis", model="distilbert-base-uncased-finetuned-sst-2-english")
    summarizer = pipeline("summarization", model="sshleifer/distilbart-cnn-12-6")
    ner = pipeline("ner", model="dslim/bert-base-NER", aggregation_strategy="simple")
    zero_shot = pipeline("zero-shot-classification", model="facebook/bart-large-mnli")
    generator = pipeline("text-generation", model="distilgpt2")
    return {
        "sentiment": sentiment,
        "summarizer": summarizer,
        "ner": ner,
        "zero_shot": zero_shot,
        "generator": generator,
    }

@lru_cache(maxsize=1)
def get_embedder():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")


app = FastAPI(title="MGX AI/ML/NLP Service", version="1.0.0")


MGX_DOMAIN = "https://254128-9b2906befd894e59b94701296ab4e3c8-4-latest.app.mgx.dev"
origins = [MGX_DOMAIN, "http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:5173", "http://127.0.0.1:5173"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


class TextIn(BaseModel):
    text: str

class SummarizeIn(BaseModel):
    text: str
    max_tokens: Optional[int] = 180

class ZeroShotIn(BaseModel):
    text: str
    labels: List[str]
    multi_label: bool = True

class EmbedBatchIn(BaseModel):
    texts: List[str]

class SearchIn(BaseModel):
    query: str
    corpus: List[str]
    top_k: int = 5

class ChatIn(BaseModel):
    prompt: str
    max_tokens: int = 64


@app.get("/health")
def health():
    return {"ok": True, "service": "MGX AI/ML/NLP Service"}

@app.post("/sentiment")
def sentiment(inp: TextIn):
    nlp = get_pipelines()["sentiment"]
    out = nlp(inp.text)[0]
    return {"label": out["label"], "score": float(out["score"])}

@app.post("/summarize")
def summarize(inp: SummarizeIn):
    nlp = get_pipelines()["summarizer"]
    # distilbart prefers shorter chunk sizes; let it auto-handle long text
    summary = nlp(inp.text, max_length=inp.max_tokens, min_length=max(30, min(120, inp.max_tokens//2)), do_sample=False)[0]["summary_text"]
    return {"summary": summary}

@app.post("/ner")
def named_entities(inp: TextIn):
    nlp = get_pipelines()["ner"]
    ents = nlp(inp.text)
    # Normalize for frontend
    return {
        "entities": [
            {"text": e["word"], "label": e["entity_group"], "score": float(e["score"]), "start": int(e["start"]), "end": int(e["end"])}
            for e in ents
        ]
    }

@app.post("/classify")
def zero_shot(inp: ZeroShotIn):
    nlp = get_pipelines()["zero_shot"]
    res = nlp(inp.text, inp.labels, multi_label=inp.multi_label)
    return {
        "labels": res["labels"],
        "scores": [float(s) for s in res["scores"]],
        "sequence": res["sequence"],
    }

@app.post("/embed")
def embed_texts(inp: EmbedBatchIn):
    model = get_embedder()
    vectors = model.encode(inp.texts, normalize_embeddings=True).tolist()
    return {"vectors": vectors}

@app.post("/search")
def semantic_search(inp: SearchIn):
    import numpy as np
    model = get_embedder()
    q = model.encode([inp.query], normalize_embeddings=True)[0]
    docs = model.encode(inp.corpus, normalize_embeddings=True)
    sims = (docs @ q).tolist()  # cosine because normalized
    # Rank
    ranked = sorted(zip(inp.corpus, sims), key=lambda x: x[1], reverse=True)[:max(1, inp.top_k)]
    return {"results": [{"text": t, "score": float(s)} for t, s in ranked]}

@app.post("/chat")
def chat(inp: ChatIn):
    gen = get_pipelines()["generator"]
    prompt = f"You are a helpful assistant. User: {inp.prompt}\nAssistant:"
    out = gen(prompt, max_new_tokens=min(256, max(8, inp.max_tokens)), do_sample=True, top_p=0.95, temperature=0.7)[0]["generated_text"]
    # Return only the assistant continuation after the last "Assistant:"
    resp = out.split("Assistant:")[-1].strip()
    return {"reply": resp}
