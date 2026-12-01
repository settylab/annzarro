/* Checks that DataTables and its extensions loaded. Was inline in index.html; a file so the page can say script-src 'self'. */
// Verify that DataTables is available
$(document).ready(function() {
    if (typeof $.fn.DataTable === 'undefined') {
        console.error("ERROR: DataTables not available! Check installation.");
    } else {
        console.info("DataTables successfully loaded and available");
    }

    // Check if DataTables extensions are loaded
    // Extensions register on $.fn.dataTable (lower-case d) under their class
    // names; the capitalised DataTable object has neither, so the old
    // check logged a false error on every load.
    const extensions = ['Buttons', 'SearchBuilder'];
    let allExtensionsLoaded = true;

    for (const ext of extensions) {
        if (!$.fn.dataTable[ext]) {
            console.error(`ERROR: DataTables ${ext} extension not available!`);
            allExtensionsLoaded = false;
        }
    }

    if (allExtensionsLoaded) {
        console.info("All DataTables extensions successfully loaded");
    }
});
