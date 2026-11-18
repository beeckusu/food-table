// Encyclopedia Delete JavaScript
// Permanently deletes the current entry after a confirmation that spells out what
// gets unlinked or moved.

document.addEventListener('DOMContentLoaded', function() {
    const pageData = document.getElementById('encyclopediaPageData');
    const deleteBtn = document.getElementById('deleteEntryBtn');
    if (!pageData || !deleteBtn) return;

    const d = pageData.dataset;

    deleteBtn.addEventListener('click', function() {
        const lines = [];
        const unlinked = [
            [parseInt(d.menuItemCount) || 0, 'reviewed/menu dish', 'reviewed/menu dishes'],
            [parseInt(d.wishlistCount) || 0, 'wishlist dish', 'wishlist dishes'],
            [parseInt(d.recipeCount) || 0, 'recipe', 'recipes'],
        ].filter(([n]) => n > 0).map(([n, one, many]) => `${n} ${n === 1 ? one : many}`);
        if (unlinked.length) lines.push(`${unlinked.join(', ')} will be unlinked (not deleted).`);
        const childCount = parseInt(d.childCount) || 0;
        if (childCount) {
            const dest = d.parentName ? `"${d.parentName}"` : 'the top level';
            lines.push(`${childCount} sub-categor${childCount === 1 ? 'y' : 'ies'} will move to ${dest}.`);
        }
        lines.push('Its images, tags and edit history will be deleted. This cannot be undone.');
        lines.push('If this is a duplicate, use "Merge into…" instead.');

        if (!confirm(`Delete "${d.entryName}"?\n\n${lines.join('\n')}`)) return;

        fetch(d.deleteUrl, {
            method: 'POST',
            headers: { 'X-CSRFToken': getCookie('csrftoken') }
        })
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                window.location.href = data.redirect_url;
            } else {
                alert(data.error || 'Failed to delete entry');
            }
        })
        .catch(error => {
            console.error('Delete error:', error);
            alert('Failed to delete entry');
        });
    });

    function getCookie(name) {
        const match = document.cookie.split(';').map(c => c.trim())
            .find(c => c.startsWith(name + '='));
        return match ? decodeURIComponent(match.substring(name.length + 1)) : null;
    }
});
