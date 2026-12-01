"""Reads of a Plotly figure that a wait may make (test infrastructure).

A plot is purged and drawn again when its table, grouping or kind changes. Between the purge and the next draw, and before its
first draw, the plot element has no `data` and no `layout`. A wait that reads them raw ("el.data.filter(...)") raises "Cannot
read properties of undefined" when it polls in that window, which a busy run hits. These expressions read them and answer
`null` while there is no figure, so a condition-based wait retries instead.

Use them in a wait predicate as an immediately called function:

    until(page, "([s, want]) => { const names = (" + BARS_OF + ")(document.querySelector(s + ' .ccnt-plot')); return !!names && names.join() === want.join(); }", [S, want])

`tests/static/test_figure_reads.py` fails a wait predicate that reads `.data` or `.layout` of a plot raw (ceilings in
`figure_reads_legacy.json` fall, never rise).
"""

#: `(sel) => data|null`: the figure's traces of the element `sel` names.
DATA_OF = "(sel) => { const gd = document.querySelector(sel); return gd && gd.data ? gd.data : null; }"
#: `(sel) => layout|null`
LAYOUT_OF = "(sel) => { const gd = document.querySelector(sel); return gd && gd.layout ? gd.layout : null; }"
#: `(plot) => names|null`: the names of a Count Plot's bar traces (legend proxies left out), null with no figure.
BARS_OF = ("(p) => (p && p.data ? p.data.filter((t) => t.meta !== 'az-legend' && t.type === 'bar').map((t) => t.name)"
           ".filter((n) => n !== undefined) : null)")
#: `(plot) => ticks|null`: the x axis' tick texts, null with no figure or no ticks.
TICKS_OF = "(p) => (p && p.layout && p.layout.xaxis && p.layout.xaxis.ticktext ? Array.from(p.layout.xaxis.ticktext) : null)"
#: `(plot) => ticks|null`: the y axis' tick texts.
YTICKS_OF = "(p) => (p && p.layout && p.layout.yaxis && p.layout.yaxis.ticktext ? Array.from(p.layout.yaxis.ticktext) : null)"
