**Write, check and share panel sets from the command line.** `annzarro panel-sets schema` lists what a panel set may contain.
`panel-sets check DATASET SET` says what is wrong with a set and where, such as a misspelt setting or a column the dataset does not have.
With `--render DIR` it also opens the set in a hidden browser, saves a picture of each panel and reports empty plots.
`panel-sets link` prints a link to the set, `panel-sets save` stores it in the dataset, and `panel-sets open` opens it in your running
AnnZarro. `panel-sets spec` explains how each plot is computed. All of them can print JSON for a script.
