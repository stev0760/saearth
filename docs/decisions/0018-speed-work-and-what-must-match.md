# 0018: The speed work of 0.9.0 and what its output must match

Date: 2026-12-13. Status: accepted (owner, 2026-12-13: "Yes. I agree", to the
recommendation "exact bytes for writers and encoders, and a bump for generation
stages").

## Context

A full build of the Lock Haven test map took 927 s on one core of 24, and any edit to a
building, road, sign or shop forces a full build (`docs/PLAN.md`, "Rust work: the first
measurements"). The owner's goal for 0.9.0 is to change a map and see it again quickly:
both a faster full build and a rebuild that redoes only what an edit touched ("0.9.0
should have both"). He cannot review Rust, so the checks must be ones he can judge by
their result.

## Decision

1. **Writers and encoders keep their bytes.** Code that turns data into file bytes (the
   texture encoder, the model, collision, archive, placement and path writers) may be
   ported or rewritten only with a gate that shows the same bytes as before: synthetic
   cases in the tests and the output hash of a full build of a test map.
2. **Generation stages may change their output**, with a generator bump and a look in
   game as the check, where keeping the old bytes would hold back the restructuring
   (explicit inputs and outputs per stage, tiles as functions of their own inputs, work
   on all cores). A change that can keep the bytes keeps them and is gated by the build
   hash; the bump is for where that is not practical.
3. **One engine, changed stage by stage.** No second engine beside the first: the tool
   builds maps at every commit. Rust is called in process from the Python engine
   (`engine/native`, PyO3), behind the same engine functions; the front doors, recipes
   and the override log do not change for the user.
4. **Rule 8 stands.** A build stays deterministic: its output does not depend on the
   number of cores, the order work finishes in, or the clock.
5. **The checks for ported code:** the gate above; the compiler, the linter with
   warnings as errors and the tests clean; no `unsafe` without a written reason; a
   measured time before and after.

## Consequences

- Maps are built again for 0.9.0, as for any generator bump.
- The third-party tool first proposed for the port (rust-anything) is not used for the
  array stages and writers: it records single functions with plain arguments and does
  not compare files (`docs/PLAN.md`). The gate is our own.
- The compiled module must be built for a release; the package step refuses to ship
  without it.
