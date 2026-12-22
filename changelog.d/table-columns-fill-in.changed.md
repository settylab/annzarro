**A table is drawn at once and its columns fill in as they arrive.** A **Cell Table** or **Gene Table** used to wait for every
column before it showed a row. It now draws its rows and shows "…" in a column that is still being read, with the header
unchanged. A column that arrives fills its cells in place, and the bottom line says "Updating… 3 of 14 columns" with a way to
stop. Each column can be stopped on its own, and one that failed says so and can be read again. A filter on a column that has not
arrived yet holds the rows until it is there and then applies exactly as saved, so the rows are never those of a filter built over
an empty column. Numbers keep their full precision in the filter and in the export.
