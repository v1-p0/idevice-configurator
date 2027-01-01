// ABOUTME: Writes a number of bytes in the unit that a person reads best.
// ABOUTME: The pages for photos, files and apps use it.
.pragma library

function text(bytes) {
    for (const [unit, name] of [[1e9, " GB"], [1e6, " MB"], [1e3, " kB"]]) {
        if (bytes >= unit)
            return (bytes / unit).toFixed(1) + name;
    }
    return bytes + " B";
}

function exact(bytes) {
    return String(bytes).replace(/\B(?=(\d{3})+$)/g, ",") + " bytes";
}
