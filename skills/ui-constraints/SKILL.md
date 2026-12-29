---
name: ui-constraints
description: "Opinionated design constraints for designing or reviewing UI so small pieces stay coherent: defaults for labels, targets, and spacing, connect and auth screen rules, and an anti-slop reject list. Does not implement."
version: 1.0.0
---

# ui-constraints

**Purpose**
Keep interface work coherent when designing or reviewing small pieces. Opinionated defaults, not a component library. This skill does not implement.

**Trigger**
Designing or reviewing interface work: labels, touch targets, layout defaults, connect or auth screens, or an anti-slop check.

## Defaults

- Light borders, minimal decoration, generous spacing. Sentence-case labels and links.
- Body readable at a normal size. Headings medium weight, tight tracking. Monospace only for code and commands.
- Labels sit above inputs. Never placeholder-only. Errors sit below the field they belong to.
- Primary action is one obvious button. Loading lives in that button, not a page-wide spinner.
- Touch targets at least 44px on phone. No horizontal scroll. Respect safe-area insets.
- Prefer native controls over custom chrome when the platform already has a good one.

## Auth and connect screens

- One job per screen: pick a provider, or succeed, or fail. Do not explain the whole product.
- Social/SSO buttons named by provider, with a real mark, equal visual weight.
- Error copy is specific and recoverable. "Connection failed" alone is not enough.
- Connecting a mailbox or an identity is not a marketing landing page. No hero, no gradient, no extra nav.

## Anti-slop

Reject by default: purple/indigo gradients, glow orbs, three-column feature grids with stock icons, "Get started" on a page that is already the start, leftover Lorem, pottery/abstract blobs as decoration.

## Variety

If the brief is generic, inject variety from outside the model (seed string) rather than asking it to "be unique."

## This skill does not

- Implement production code.
- Invent a second messenger, a new auth provider, or copy that names real customers.

## Attribution

Stance from `ibelick/ui-skills` (MIT catalog of design-engineer constraints) plus Open Design's login-flow checklist ideas. Recipe here is original; do not paste upstream files.

*Last updated: 2026-12-29*
