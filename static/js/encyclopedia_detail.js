// Edit and merge actions on the encyclopedia entry page.

document.addEventListener('DOMContentLoaded', function() {
    const pageData = document.getElementById('encyclopediaPageData');
    if (!pageData || !window.EncyclopediaEntryModal) return;

    const entryId = parseInt(pageData.dataset.entryId, 10);
    const entryName = pageData.dataset.entryName;

    document.getElementById('editEntryBtn').addEventListener('click', function() {
        EncyclopediaEntryModal.open({
            entryId,
            // Renaming changes the slug, so go to the entry's (possibly new) address
            onSaved: entry => { window.location.href = `/encyclopedia/${encodeURIComponent(entry.slug)}/`; }
        });
    });

    // Placeholders listed under Similar Dishes open for editing in place
    document.querySelectorAll('.encyclopedia-placeholder').forEach(link => {
        link.addEventListener('click', function(e) {
            e.preventDefault();
            EncyclopediaEntryModal.open({
                entryId: link.dataset.placeholderId,
                onSaved: () => window.location.reload()
            });
        });
    });

    document.getElementById('mergeEntryBtn').addEventListener('click', function() {
        EncyclopediaEntryModal.pick({
            title: 'Merge Into Another Entry',
            label: 'Find the entry to keep instead of:',
            subject: entryName,
            allowCreate: false,
            filter: entry => entry.id !== entryId,
            onPicked: confirmAndMerge
        });
    });

    function confirmAndMerge(target) {
        const message =
            `Merge "${entryName}" into "${target.name}"?\n\n` +
            `All reviews, wishlist dishes, recipes, sub-categories, images and tags will move to ` +
            `"${target.name}", and "${entryName}" will be deleted. Blank fields on ` +
            `"${target.name}" are filled in from "${entryName}". This cannot be undone.`;
        if (!confirm(message)) return;

        fetch(pageData.dataset.mergeUrl, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
            body: JSON.stringify({ target_id: target.id })
        })
        .then(response => response.json())
        .then(data => {
            if (data.success) window.location.href = data.target.url;
            else showToast('Error', data.error || 'Failed to merge entries', 'danger');
        })
        .catch(error => {
            console.error('Merge error:', error);
            showToast('Error', 'Failed to merge entries', 'danger');
        });
    }
});
