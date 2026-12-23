# ADR 0008: No frontend framework for now

## Status

Accepted (2026-12-23).

## Context

The UI is Django templates, Bootstrap and vanilla JavaScript served without a build step. Shared
helpers live in `static/JS/Common.js`. The scripts total about 4,100 lines; the largest screens are
market search and seller listings. Most screens fetch data and render a list.

The Content Security Policy has no `unsafe-eval`. Vue without a build step compiles templates in
the browser and would require it.

## Decision

Do not introduce a frontend framework. Keep vanilla JavaScript with the shared helpers.

## Revisit when

- Updating several parts of a screen by hand keeps causing display inconsistencies.
- The same component has to be rebuilt on three or more screens.
- Screens with continuous in-page editing, such as inventory management, grow substantially.

A trial then starts with one screen (seller listings is a candidate) using Preact with htm, which
needs neither a build step nor `unsafe-eval`. Verify that before adopting it.
