**A cell with an infinite value is counted once in the server's reply for a Count Plot.** On an axis with bins such a cell was
reported as a cell without a value and again as one outside the range. It is now only a cell without a value. The plots are the same.
This matters to scripts that read `n_outside`.
