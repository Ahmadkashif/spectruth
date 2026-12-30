# spectruth

Programs are written, and often generated, from an API's published OpenAPI document, and the document is often not quite what the service does. spectruth compares recorded real answers with the document and lists each place where they differ, once, with the correction it needs.

![The spectruth page: 14 mismatches between the weather.gov API and its document](demo/screenshot.png)

## Quick start

```sh
uv run spectruth demo      # offline, under a second, writes demo/index.html
uv run pytest
```

Use it on another API:

```sh
uv run spectruth record plan.json --base https://api.example.org --out data/responses.jsonl
uv run spectruth check openapi.json data/responses.jsonl     # exit code 1 if a client could break
```

`examples/weather-gov-plan.json` shows a plan. A step names a path from the document, and its values are listed or picked out of earlier answers.

## What it found

On 2026-12-30 it recorded 308 answers from 68 of the 71 GET endpoints of the US National Weather Service API and compared them with version 3.15.0 of its document. 14 places did not match, and 4 more objects carry fields the document never mentions. Some examples:

- **A trap in the document.** `temperatureTrend` is documented as text or null, with the list `rising, falling`. Null is not in the list, so a strict client must reject it, and it was null in all 1,714 forecast periods. The same mistake affects five other fields.
- **Coordinates the wrong way round.** GeoJSON puts longitude first. In aviation warnings (SIGMETs and center weather advisories), 585 recorded shapes (some came back from more than one endpoint) have a second number beyond 90, which cannot be a latitude. A map would draw them in the wrong place.
- **Fields that are not allowed.** Station observations say no other fields may appear, and all 318 carried `provider` and `subProvider`.
- **Calm wind.** `windDirection` was an empty text, which is not on the list, in 75 forecast periods. In the hourly forecast, all 74 had a wind speed of 0 mph.

A difference does not say who is wrong. It may be the document or the service.

## How well does it work?

**Is the comparison right?** On the kinds that JSON Schema covers, its verdict was compared with the independent `jsonschema` library, on the recorded answers and on changed copies. They agreed on all 1,227 bodies, 707 of them bad. The same test runs in this repo on a made-up API.

**Would it notice a change?** 200 blind changes of each kind were planted in recorded answers. The table shows how many raised a new difference. The plain validator is the same comparison without the checks for undocumented fields, formats and coordinate order.

| Change | Plain validator | spectruth |
|---|---|---|
| A value becomes null | 66% | 66% |
| A field disappears | 16% | 16% |
| Text becomes a number, or the reverse | 80% | 80% |
| A text value never seen before | 18% | 36% |
| A new field appears | 59% | 78% |

It beats the plain validator on two of the five and is equal on the other three. A vanished field is rarely noticed because the document marks few fields as required.

## How it works

1. `record` follows a plan with GET requests only, about one a second or slower. It waits longer after an error and never asks for the same thing twice.
2. `check` walks each answer and its schema together, through `$ref`, `allOf`, `oneOf` and `anyOf`. For a choice it uses the closest option.
3. Differences are counted under the named schema they belong to, so one mistake used by six endpoints is one entry.
4. No language model is used, and the package has no dependencies.

## Run the full comparison again

The recorded answers are not in this repo. To make your own (about 10 minutes at a polite pace) and replace the stored totals:

```sh
mkdir -p data
curl -A spectruth-conformance-check/0.1 -o data/openapi.json https://api.weather.gov/openapi.json
uv run spectruth record examples/weather-gov-plan.json --base https://api.weather.gov --seconds 900
uv run spectruth check data/openapi.json data/responses.jsonl
uv run spectruth summarise data/openapi.json data/responses.jsonl
```

The weather changes, so your counts will differ.

## Limits

- One day in one season. An endpoint with no difference may still have one.
- Some endpoints gave only an error, a redirect, an image or XML, so only the status and type were checked. The page marks them.
- Coordinate order is reported only when it is certain, so swapped shapes near the equator or in the eastern Atlantic are missed.
- It covers the parts of JSON Schema that this document uses. `not`, `if`, `patternProperties` and discriminators are not checked, and response headers are not compared.
- JSON documents in OpenAPI 3 only.

## Data

Information from the US National Weather Service, which is in the public domain. This project is unofficial and not endorsed by it. See [DATA_LICENSES.md](DATA_LICENSES.md). The code is under the [MIT licence](LICENSE).
