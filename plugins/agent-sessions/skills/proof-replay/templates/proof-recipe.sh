#!/bin/sh
# proof-recipe: 1
# ticket: TT-0000
# fact: <the one fact, same sentence as the ticket>
# expected: <the one observation that proves it>
# where: dev | staging | prod | other (<which>)
# persona: <persona name or "none">
# preconditions: <shape of the data needed>
# env: BASE_URL, API_TOKEN
# mutation: none | own-data | mutates
# first-run: <YYYY-MM-DD>, version <deployed tag or SHA>
set -eu
curl -fsS -H "Authorization: Bearer ${API_TOKEN}" "${BASE_URL}/version"
