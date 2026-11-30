/* Checks that the libraries the app needs loaded. Was inline in index.html; a file so the page can say script-src 'self'. */
document.addEventListener('DOMContentLoaded', function() {
    // Verify critical libraries are loaded
    const requiredLibs = [
        { name: 'jQuery', test: function() { return typeof $ !== 'undefined'; } },
        { name: 'Bootstrap', test: function() { return typeof bootstrap !== 'undefined'; } },
        { name: 'Plotly', test: function() { return typeof Plotly !== 'undefined'; } },
        { name: 'DataTables', test: function() { return typeof $.fn.DataTable !== 'undefined'; } },
        { name: 'DataTables.Buttons', test: function() { return typeof $.fn.dataTable.Buttons !== 'undefined'; } },
        { name: 'DataTables.SearchBuilder', test: function() { return typeof $.fn.dataTable.SearchBuilder !== 'undefined'; } },
        { name: 'DataTables.Select', test: function() { return typeof $.fn.dataTable.select !== 'undefined'; } },
        { name: 'DataTables.FixedHeader', test: function() { return typeof $.fn.dataTable.FixedHeader !== 'undefined'; } }
    ];

    let allLoaded = true;
    requiredLibs.forEach(function(lib) {
        if (!lib.test()) {
            console.error(`ERROR: ${lib.name} not loaded properly!`);
            allLoaded = false;
        }
    });

    if (allLoaded) {
        console.info('All dependencies loaded successfully');
    } else {
        console.error('Some dependencies failed to load - application may not function correctly');
    }
});
