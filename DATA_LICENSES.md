# Data

## US National Weather Service API and its OpenAPI document

- **Source:** https://api.weather.gov, document at https://api.weather.gov/openapi.json (version 3.15.0).
- **Fetched:** 2026-12-30, with `spectruth record`: GET requests to endpoints in the published document only, about one every two seconds, a longer pause after errors, User-Agent `spectruth-conformance-check/0.1`.
- **Terms:** https://www.weather.gov/documentation/services-web-api, read 2026-12-30: "All of the information presented via the API is intended to be open data, free to use for any purpose." https://www.weather.gov/disclaimer, read 2026-12-30: information is "in the public domain, unless specifically noted otherwise, and may be used without charge for any lawful purpose", as long as you do not claim it as your own, imply endorsement, or present modified content as official government material.
- **robots.txt:** https://api.weather.gov/robots.txt, read 2026-12-30, says `User-agent: *` and `Disallow: /`. That shuts out crawlers. This project does not crawl: it calls documented endpoints, which the API page invites programs to do. Both statements are given here so readers can judge.
- **In this repo:** no recorded answers and not the full document. `src/spectruth/bundled/results.json` holds totals, endpoint paths, field names and one short snippet per difference, with only the piece of schema that snippet needs. Snippets are shortened and unofficial. The National Weather Service does not endorse this project.

## Made-up data

`tests/made_up.py` holds an invented shop API and invented answers. They are used only to test the comparison. No result on the page comes from them.
