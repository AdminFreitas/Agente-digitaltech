---
name: editorial-seo
description: Apply editorial SEO and generative-search quality checks to DigitalTech content without keyword stuffing or changing public slugs.
---

# Editorial SEO — DigitalTech

## Existing implementation
agents/seo.py produces SEO/GEO metadata, keywords, tags, Open Graph fields, image alt text, entities, questions, and internal quality scores. This skill is a checklist, not a replacement SEO agent.

## Checklist
1. Match the search intent and reader question actually answered by the article.
2. Use a specific, accurate title and a useful meta description.
3. Use meaningful H2/H3 headings that reflect the article structure.
4. Add only tags that identify real entities, technologies, or concepts.
5. Describe images accurately in alt text; do not repeat the article title as generic alt text.
6. Make definitions and important answers explicit for readers and retrieval systems.
7. Suggest internal links only when the destination is relevant and exists.
8. Preserve the current public slug. Do not rename URLs automatically.
9. Avoid keyword stuffing, clickbait, invented facts, and claims of ranking guarantees.
10. Prefer usefulness, accuracy, originality, and clear structure over arbitrary word counts.
