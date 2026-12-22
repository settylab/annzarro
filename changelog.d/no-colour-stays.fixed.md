**A Cell Plot or Gene Plot whose color you set to None keeps it.** After a reload, Back and Forward, Undo, or from a link or a saved panel
set, such a plot came back colored by the dataset's default (`leiden`, a clustering column or `highly_variable`). Now only a new plot gets
that default. A plot that an earlier version saved without a color, because its dataset had no such column, now also stays without one when
it is opened on a dataset that has one.
