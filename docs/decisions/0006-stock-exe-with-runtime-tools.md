# 0006: Stock executable, runtime tools allowed

Date: 2026-11-24. Status: accepted (owner's decision).

## Decision

The map must install on a stock San Andreas 1.0 US install the way other mods do.

- **Not allowed:** a rebuilt or replaced executable, or anything built from
  reverse-engineered engine source.
- **Allowed and encouraged:** ASI plugins (our own included), limit adjusters
  (fastman92's, Open Limit Adjuster), CLEO, ModLoader and other ordinary mod tools.
  Patching the running game's memory from a plugin is in this category.

## Consequences

- Stock limits are not hard walls. When one binds, raising it with a limit adjuster
  or from our own plugin is an acceptable answer.
- Every such dependency is recorded with its licence and whether it can be bundled.
  fastman92's limit adjuster cannot be bundled; the user installs it.
- The generator should still prefer staying inside stock limits where that costs
  little, because each extra tool is a setup step for the user and a point of failure.
  Preflight reports which limits a map needs raised.
- Reading reverse-engineered source to understand behaviour is how the research is
  done. Shipping it or building from it is what is excluded.

This settles the question left open in the handoff's section 12, item 2, as far as
"may we use a limit adjuster at all". Which one, and for which limits, is still open.
