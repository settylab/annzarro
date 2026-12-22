**In Safari a saved date filter works on a column that holds an impossible day.** One value such as 2024-02-30 made Safari read the whole
column as text, so a filter such as **Before** 2024-02-10 let every row pass. The column is one of dates there too, as in Chrome, and the
impossible day passes no comparison.
