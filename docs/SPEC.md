# spectruth: specification

**User.** A developer whose program calls someone else's HTTP API and who relies on its published OpenAPI document.

**Core idea.** Compare recorded real answers with the document, and report each difference once, at the place in the document that needs the correction.

## Criteria

1. Each kind of difference is reported: null where it is not allowed, missing required field, wrong type, value not on the list, bad format or pattern, undocumented field, extra field where none is allowed, unlisted status code, unlisted content type, and GeoJSON coordinates in the wrong order.
2. On the kinds an ordinary JSON Schema validator covers, the verdict is the same as an independent validator's, on answers that match and on answers with planted changes.
3. A schema used by many endpoints gives one finding, with the number of values, answers and endpoints.
4. Recording is slow and polite: GET only, at least half a second between requests, longer after an error, nothing asked twice, redirects not followed.
5. The demo works offline. It re-checks a short stored snippet for every difference and labels totals from the full run as recorded results with their date.
6. The share of planted changes that are noticed is measured against a plain validator.
7. No recorded answers, contact details or full API document are in the repo.

## Out of scope

Requests that change data, APIs that need a login, OpenAPI 2, documents in YAML, writing the corrected document, and deciding whether the document or the service is right.
