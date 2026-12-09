"""Formal console parameter-state projection. The current snapshot owns status; this is only paint."""

STATE_STYLE = {
    "neutral": {"background": "#ffffff", "border": "#dfe3e8"},
    "dirty": {"background": "#fff3cf", "border": "#d4a23b"},
    "pending": {"background": "#e5f1ff", "border": "#3b82f6"},
    "failed": {"background": "#fff0ee", "border": "#e05656"},
    "compiled": {"background": "#e7f5ee", "border": "#4caf50"},
}


def field_style(state):
    style = STATE_STYLE.get(state, STATE_STYLE["neutral"])
    return (f"QLineEdit {{ background:{style['background']};"
            f" border:1px solid {style['border']}; border-radius:4px; }}")
