**A table filter on numbers leaves out the rows without a value.** An empty cell counted as 0, so **Less Than** 5 or **Equals** 0 kept it, and the
linked plots, the counts and **Export CSV** followed. It now passes no comparison, **Not** and **Not Between** included, as in a date
column; **Empty** finds it. This holds for a column whose values are all numbers, also when stored as text, such as clusters "0" to "4". A saved filter on a column with gaps can therefore keep fewer rows than before. Add an **Empty** condition
joined by **OR** to have them back.
