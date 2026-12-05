"""grounded: citation-verified retrieval-augmented generation.

A small, dependency-light retrieval core with an evaluation-first design: every
component produces a trace, and every benchmark number comes from a committed
dataset and a reproducible command.
"""

from grounded.chunking import ChunkingConfig, chunk_document
from grounded.embeddings import Embedder, FastEmbedEmbedder, HashingEmbedder
from grounded.generation import (
    Generator,
    OpenAICompatibleGenerator,
    TemplateGenerator,
    validate_citations,
)
from grounded.index import DenseIndex, FusionConfig, reciprocal_rank_fusion
from grounded.pipeline import GroundedPipeline, PipelineConfig, build_searcher
from grounded.types import Answer, Chunk, Citation, Hit, Trace

__all__ = [
    "Answer",
    "Chunk",
    "ChunkingConfig",
    "Citation",
    "DenseIndex",
    "Embedder",
    "FastEmbedEmbedder",
    "FusionConfig",
    "Generator",
    "GroundedPipeline",
    "HashingEmbedder",
    "Hit",
    "OpenAICompatibleGenerator",
    "PipelineConfig",
    "TemplateGenerator",
    "Trace",
    "build_searcher",
    "chunk_document",
    "reciprocal_rank_fusion",
    "validate_citations",
]

__version__ = "0.1.0"
