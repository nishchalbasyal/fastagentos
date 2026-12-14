---
name: accessible-ui-components
description: Checklist and patterns for building accessible React components (semantics, labels, keyboard, focus, contrast). Use when creating or changing interactive UI.
---

# Accessible UI components

Before you finish any interactive component, check each item:

1. **Semantics.** Use the native element: `<button>` for actions, `<a href>` for navigation, `<label>` with `<input>`. Use ARIA only when no native element fits.
2. **Names.** Every control has an accessible name: visible text, a `<label>`, or `aria-label` for icon-only controls.
3. **Keyboard.** Everything works with the keyboard alone. Tab order follows the visual order. Custom widgets handle Enter, Space and Escape as users expect.
4. **Focus.** Focus is always visible (do not remove outlines without a replacement, e.g. Tailwind `focus-visible:ring-2`). Dialogs move focus in, trap it, and restore it on close.
5. **State.** Disabled, pressed, expanded and invalid states are exposed (`disabled`, `aria-pressed`, `aria-expanded`, `aria-invalid` + `aria-describedby` for error text).
6. **Contrast.** Text meets WCAG 2.2 AA: 4.5:1, or 3:1 for large text and UI boundaries.
7. **Motion.** Respect `prefers-reduced-motion` for non-essential animation.

If the project has testing-library tests, query by role and name (`getByRole('button', { name: 'Save' })`). That doubles as an accessibility check.
