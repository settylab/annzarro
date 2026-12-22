/**
 * The words of the Cell-Gene entry list that are new in 0.9.1 (US spelling), apart from vocabulary.js, which is at its length ceiling:
 * the single-gene chips, the Add genes ▾ item for the focused gene, the toggle and Split.
 */
export const ENTRY_WORDS = Object.freeze({
    list: 'Genes of the plot',
    add: Object.freeze({
        heading: 'Single gene',
        label: (gene) => `${gene} (focused gene)`,
        noGene: 'Focused gene',
        name: (gene) => `Add ${gene}, the focused gene, as a row of its own`
    }),
    toggle: Object.freeze({
        group: (name) => `Show ${name} as`,
        genes: 'Genes',
        set: 'One row',
        genesTip: 'One row per gene.',
        setTip: 'One row for the whole list.'
    }),
    split: Object.freeze({
        button: 'Split',
        tip: 'Show both: its genes, and one row for the whole list.',
        name: (name) => `Split ${name} into Genes and One row`,
        group: (name) => `Halves of ${name}`,
        genes: 'Genes',
        set: 'One row',
        removeName: (form, name) => (form === 'genes'
            ? `Remove the Genes half. ${name} becomes a normal section again, shown as one row.`
            : `Remove the One-row half. ${name} becomes a normal section again, shown as its genes.`)
    }),
    make: Object.freeze({
        button: (n) => (n < 2 ? 'Make a signature (needs 2 genes)' : `Make a signature from these ${n} genes`),
        needTwo: 'A signature needs at least 2 genes.',
        tip: (n) => `Replaces the ${n} single genes by one section. A signature lists its genes by name.`,
        field: 'Name of the new signature',
        ok: 'Make the signature',
        cancel: 'Cancel',
        hint: 'Enter makes it, Escape cancels.',
        defaultName: (title) => `Genes of ${title}`,
        said: (name, n) => `Made signature ${name} from ${n} genes. Its genes are listed by name.`
    }),
    describe: Object.freeze({
        section: (i, n, summary, both) => `Position ${i + 1} of ${n}. ${summary}. ${both ? 'Split: shown as its genes and as one row. ' : ''}Alt+Up and Alt+Down move it.`,
        chip: (i, n) => `Position ${i + 1} of ${n}. A single gene. Alt+Up, Alt+Down, Alt+Left and Alt+Right move it.`
    }),
    chip: Object.freeze({
        focus: (gene) => `Focus ${gene}`,
        tip: (gene) => `${gene}, a single gene. Click to focus it.`,
        remove: (gene) => `Remove ${gene}`,
        more: (gene) => `More for ${gene}`,
        missing: (gene) => `${gene} is not in this dataset; no row is drawn.`
    })
});
