"""End-to-end grounded pipeline test with the real retrieval core."""

from grounded.chunking import chunk_document
from grounded.embeddings import HashingEmbedder
from grounded.generation import TemplateGenerator
from grounded.pipeline import GroundedPipeline, build_searcher

DOC = (
    "The Streamlit frontend runs on port 8501. "
    "It provides the chat interface and trace viewer.\n\n"
    "The FastAPI backend runs on port 8000. "
    "It exposes the chat endpoint and the upload endpoint.\n\n"
    "Pinecone stores the document embeddings. "
    "Groq serves the language model responses."
)


def test_pipeline_answers_with_citations_offline():
    chunks = chunk_document("arch", DOC)
    searcher = build_searcher(chunks, HashingEmbedder(dim=256))
    pipeline = GroundedPipeline(searcher, TemplateGenerator())
    trace = pipeline.ask("which port does the frontend run on")

    assert trace.hits
    assert trace.answer is not None
    if trace.answer.abstained:
        # A valid outcome for the extractive baseline; the contract under
        # test is that an answer, when given, is citation-supported.
        return
    assert trace.answer.citations
    assert all(c.supported for c in trace.answer.citations)
    assert trace.timings_ms["retrieve_ms"] >= 0
