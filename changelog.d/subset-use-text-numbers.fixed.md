**Use in the cell subset dialog keeps the cells the table keeps.** A filter on clusters stored as text ("0" to "4") was copied as a filter that no cell
passes. Such a column is now read as numbers, as the table reads it, and **Not Between** is copied too. **Not** on a text or Yes/No column also
keeps the cells without a value, and on a date column it leaves them out, as in the table. A Yes/No column with missing values, or stored as a category, can be copied too.
A condition on dates that are not all written as YYYY-MM-DD is said to be not copied, where it gave wrong cells. Subsets in saved links keep their cells.
