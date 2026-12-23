"""Small pure-Python Markdown renderer for the AI result page.

Handles headings (#, ##, ###), bullets, bold, blockquotes, simple pipe tables,
and escapes HTML in the input so uploaded/answer text cannot inject markup.
"""
import html
import re


def _inline(text: str) -> str:
    t = html.escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"`(.+?)`", r"<code>\1</code>", t)
    return t


def render_markdown(md: str) -> str:
    lines = (md or "").splitlines()
    out = []
    in_ul = False
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()
        if not stripped:
            if in_ul:
                out.append("</ul>"); in_ul = False
            i += 1
            continue

        # pipe table block
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            if in_ul:
                out.append("</ul>"); in_ul = False
            header = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            t = ["<table><thead><tr>"]
            t += [f"<th>{_inline(c)}</th>" for c in header]
            t.append("</tr></thead><tbody>")
            for r in rows:
                t.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>")
            t.append("</tbody></table>")
            out.append("".join(t))
            continue

        if stripped.startswith("### "):
            if in_ul: out.append("</ul>"); in_ul = False
            out.append(f"<h3>{_inline(stripped[4:])}</h3>")
        elif stripped.startswith("## "):
            if in_ul: out.append("</ul>"); in_ul = False
            out.append(f"<h2>{_inline(stripped[3:])}</h2>")
        elif stripped.startswith("# "):
            if in_ul: out.append("</ul>"); in_ul = False
            out.append(f"<h1>{_inline(stripped[2:])}</h1>")
        elif stripped.startswith(">"):
            if in_ul: out.append("</ul>"); in_ul = False
            out.append(f"<blockquote>{_inline(stripped.lstrip('> ').strip())}</blockquote>")
        elif stripped.startswith("- ") or stripped.startswith("* "):
            if not in_ul:
                out.append("<ul>"); in_ul = True
            out.append(f"<li>{_inline(stripped[2:])}</li>")
        else:
            if in_ul: out.append("</ul>"); in_ul = False
            out.append(f"<p>{_inline(stripped)}</p>")
        i += 1
    if in_ul:
        out.append("</ul>")
    return "\n".join(out)
