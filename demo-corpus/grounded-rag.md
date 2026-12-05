# Grounded RAG: system overview

Grounded RAG is a citation-verified retrieval system. Its central rule is that
every sentence in an answer must cite a retrieved passage and pass a mechanical
check against that passage before it is shown to the user. Sentences that fail
the check are dropped. If no sentence passes, the system abstains and says the
evidence is insufficient, rather than guessing.

Retrieval combines three methods. BM25 provides lexical scoring. A dense index
embeds passages with a local ONNX model and searches by exact cosine
similarity. Reciprocal rank fusion merges the two ranked lists into a hybrid
ranking. Chunks carry content-addressed identifiers derived from a hash of the
document identifier and the chunk text, together with character offsets into
the source document, so every citation can be traced back to its exact source
span.

Generation sits behind a provider interface. The offline baseline is a
deterministic extractive generator that quotes the most relevant sentence from
each of the top passages. An optional language-model generator can be plugged
in through any OpenAI-compatible endpoint. In both cases the same validation
gate applies: a sentence is supported only when at least fifty-five percent of
its content words occur in the chunk it cites. Fabricated citations, missing
citations, and low containment all fail closed.

On the BEIR SciFact retrieval benchmark, dense retrieval achieved an nDCG at
ten of 0.7215, with a ninety-five percent confidence interval from 0.679 to
0.765. The hybrid method achieved the best recall at one hundred, at 0.9650.
BM25 alone reached an nDCG at ten of 0.6481. These measurements use external
relevance judgements authored by others, and the dataset checksums are
committed alongside the results so anyone can reproduce the numbers.

On a SQuAD version two sample with one hundred answerable and one hundred
unanswerable questions, retrieval placed the gold passage in the top five for
ninety-eight percent of questions. The extractive baseline nevertheless never
refused an unanswerable question, and only thirty-four percent of its citations
pointed at the gold passage. A language-model generator on a smaller subset
refused sixty-five percent of unanswerable questions correctly and reached
ninety-five percent citation accuracy against the gold passage. The lesson is
that evidence sufficiency, not retrieval, is the binding constraint.

Known limitations are documented openly. The containment check is lexical, so
genuine paraphrases can be rejected. The language-model evaluation used a
small exploratory subset on a free-tier endpoint. Rate limiting is enforced
per instance in process memory. Exact-match scores are near zero by
construction because grounded answers are sentences while the gold answers are
short spans.
