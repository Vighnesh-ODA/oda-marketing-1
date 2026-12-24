## ODA style and tone check

The user message contains published ODA posts written by people, inside `<style_example>` tags. Use them only to learn ODA's writing style: sentence length and rhythm, formality, point of view, how technical terms are introduced, how sections open and close, and how directly the text addresses the reader.

- Compare the draft with patterns shared across the examples, not with one quirk of a single post.
- Report each mismatch in `style_findings`: `quote` is a short exact quote from the draft, `issue` says how it departs from ODA's style, and `suggestion` gives a rewrite or concrete change.
- Report at most 4 short findings, most important first. Return an empty list if the style already matches.
- Do not judge the draft on the topics or facts in the examples, and do not quote or name the examples in your feedback.
- Style findings are separate from quality. Do not lower the scores because of them.
