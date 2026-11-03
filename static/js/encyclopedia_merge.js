// Encyclopedia Merge JavaScript
// Merges the current (duplicate) entry into another existing entry, picked via the
// shared encyclopedia link modal (window.EncyclopediaLinkModal from encyclopedia_link.js).

document.addEventListener('DOMContentLoaded', function() {
    const pageData = document.getElementById('encyclopediaPageData');
    const mergeBtn = document.getElementById('mergeEntryBtn');
    const modalElement = document.getElementById('encyclopediaLinkModal');
    if (!pageData || !mergeBtn || !modalElement || !window.EncyclopediaLinkModal) return;

    const entryId = parseInt(pageData.dataset.entryId);
    const entryName = pageData.dataset.entryName;
    const mergeUrl = pageData.dataset.mergeUrl;

    mergeBtn.addEventListener('click', function() {
        window.EncyclopediaLinkModal.openForSelection({
            title: 'Merge Into Another Entry',
            searchLabelPrefix: 'Find the entry to keep instead of:',
            nameForDisplay: entryName,
            allowCreate: false,
            filterResults: (results) => results.filter(entry => entry.id !== entryId),
            onResultSelected: (entry) => confirmAndMerge(entry)
        });
    });

    function confirmAndMerge(target) {
        const message =
            `Merge "${entryName}" into "${target.name}"?\n\n` +
            `All reviews, wishlist dishes, recipes, sub-categories, images and tags will move to ` +
            `"${target.name}", and "${entryName}" will be deleted. Blank fields on ` +
            `"${target.name}" are filled in from "${entryName}". This cannot be undone.`;
        if (!confirm(message)) return;

        fetch(mergeUrl, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCookie('csrftoken')
            },
            body: JSON.stringify({ target_id: target.id })
        })
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                window.location.href = data.target.url;
            } else {
                alert(data.error || 'Failed to merge entries');
            }
        })
        .catch(error => {
            console.error('Merge error:', error);
            alert('Failed to merge entries');
        });
    }

    function getCookie(name) {
        const match = document.cookie.split(';').map(c => c.trim())
            .find(c => c.startsWith(name + '='));
        return match ? decodeURIComponent(match.substring(name.length + 1)) : null;
    }
});
