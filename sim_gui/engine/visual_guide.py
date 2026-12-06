"""The agent's visuals: a mockup, a diagram or a small chart drawn right in its answer.

Every request carries only the tool's short description (VISUAL_TOOL_DOC); the rules for drawing
(VISUAL_GUIDE) come back from the tool when the agent is about to draw, and leave the context with
the turn's other tool results.
"""
from __future__ import annotations

VISUAL_TOOL_DOC = (
    "Draw a visual right in your answer: a UI mockup or variants side by side, a diagram, a small chart "
    "or an interactive explainer, in a ```visual block that the chat shows as a picture in the user's "
    "theme. Call this once before your first visual of the turn: it returns how to write one. Use a "
    "visual when a picture explains better than words; not for plain text, lists, tables or code."
)

# The app's own icons a visual may use (sim_gui/frontend/icons.js); tests keep the two in step.
VISUAL_ICONS = (
    "folder", "files", "search", "settings", "plus", "minus", "close", "check", "chevron-down",
    "chevron-right", "arrow-right", "arrow-up", "arrow-left", "globe", "plan", "quote", "shield", "lock",
    "key", "bug", "code", "terminal", "chat", "eye", "edit", "copy", "trash", "clock", "bell", "bookmark",
    "cpu", "layers", "zap", "flask", "chart", "activity", "agents", "image", "mic", "sliders", "refresh",
    "diff", "panel-left", "panel-right", "spark", "book", "link", "info", "plug", "sun", "moon",
)

VISUAL_GUIDE = """# Visuals in your answer

A visual is a fenced block in your answer, with the language `visual`:

```visual
<div style="display:flex;gap:12px">...</div>
```

The chat draws it at once, in the chat column (about 800 px wide); its height follows its content.
The user can switch to its code. Write the text of your answer around it as usual.

## When
- A UI mockup, or two or three variants of one side by side; a layout; a flow, an architecture or a
  timeline; a small chart; an explainer with a slider or a toggle.
- Not for what Markdown already does well: text, lists, tables, code. Explanations go in your answer,
  not inside the visual. One visual per answer, two at most.

## How to write it
- An HTML fragment: no <!doctype>, <html>, <head> or <body>. Use inline style="..." or one short
  <style> at the top. Scripts may run; put them at the end.
- Colours only from the user's theme, so the visual fits their light, dark or own theme:
  var(--bg) the chat's background, var(--card) a raised surface, var(--panel) a side surface,
  var(--ink) text, var(--muted) secondary text, var(--subtle) hints, var(--line) borders and dividers,
  var(--hover) a hovered row, var(--accent) and var(--accent-soft) for the one thing to look at
  (var(--on-accent) for text on --accent), var(--green) good, var(--warn) careful, var(--danger) bad.
  No other colours, no gradients, shadows or glow.
- The body already uses var(--font-ui) at 13 px; var(--font-code) for code. Keep text 11-16 px,
  weights 400 and 600.
- Borders 1px solid var(--line); corners 8px, 12px for cards. Flat, compact, room to breathe.
- Layout by what you draw: wide things (a toolbar, a form, a page, a long row of buttons) go one under
  another, each the full width; small things (cards, options, numbers) side by side in a grid that
  wraps in a narrow window: display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr)).
  Never squeeze a wide mockup into a narrow column.
- Icons: <i data-icon="NAME"></i>, sized by font-size and coloured by color. Names: {icons}.
- <button>, <input>, <select> and <textarea> are already styled; write them plain.
- Nothing from outside: no scripts, fonts, images or styles from the internet (the app may be
  offline and they are not shown). Draw charts and pictures with inline <svg> or HTML.
- sendPrompt("text") puts the text into the user's message box; they send it. Use it for buttons that
  carry a choice back to you, such as "Build variant 2 ↗".
- Mockups of the user's own app: draw them in its own words and layout, not in this chat's.

## Example: two variants of a toolbar, one under the other (each is wide)
```visual
<div style="display:flex;flex-direction:column;gap:12px">
  <div style="border:1px solid var(--line);border-radius:12px;padding:12px;background:var(--card)">
    <div style="color:var(--muted);font-size:12px;margin-bottom:8px">Variant 1: icons only</div>
    <div style="display:flex;gap:14px;align-items:center"><i data-icon="plus"></i><i data-icon="folder"></i>
      <i data-icon="plan"></i><i data-icon="globe"></i><span style="margin-left:auto;font-weight:600">Model</span></div>
  </div>
  <div style="border:2px solid var(--accent);border-radius:12px;padding:12px;background:var(--card)">
    <div style="color:var(--muted);font-size:12px;margin-bottom:8px">Variant 2: one menu</div>
    <div style="display:flex;gap:14px;align-items:center"><i data-icon="plus"></i><i data-icon="folder"></i>
      <span><i data-icon="sliders"></i> Mode</span><span style="margin-left:auto;font-weight:600">Model</span></div>
  </div>
</div>
<div style="display:flex;gap:8px;margin-top:10px">
  <button onclick="sendPrompt('Build variant 1')">Variant 1 ↗</button>
  <button onclick="sendPrompt('Build variant 2')">Variant 2 ↗</button>
</div>
```

## Example: small options side by side
```visual
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px">
  <div style="border:1px solid var(--line);border-radius:12px;padding:12px;background:var(--card)">
    <div style="font-weight:600"><i data-icon="zap"></i> Fast</div>
    <div style="color:var(--muted)">One request, no plan</div></div>
  <div style="border:1px solid var(--line);border-radius:12px;padding:12px;background:var(--card)">
    <div style="font-weight:600"><i data-icon="plan"></i> Careful</div>
    <div style="color:var(--muted)">A plan, then the work</div></div>
</div>
```
""".replace("{icons}", ", ".join(VISUAL_ICONS))


def visual_guide() -> str:
    return VISUAL_GUIDE
