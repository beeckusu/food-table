// Links and unlinks dishes and encyclopedia entries, for both presentations:
//  - the badge (templates/components/encyclopedia_link_badge.html), and
//  - the "Linked to: ..." line on the review page (templates/review/detail.html).
// Handlers are delegated, so they keep working when a control is swapped for its
// opposite and for content that is added to the page later.

document.addEventListener('DOMContentLoaded', function() {
    if (!window.EncyclopediaEntryModal) return; // Not staff

    // Dishes other than ReviewDishes (e.g. anticipated ones) set data-link-url.
    function linkUrlFor(button) {
        return button.dataset.linkUrl || `/api/dishes/${button.dataset.dishId}/link/`;
    }

    function truncate(text, length) {
        return text.length > length ? text.slice(0, length - 1) + '…' : text;
    }

    function renderBadge(badge, entry) {
        const linked = Boolean(entry);
        badge.className = linked
            ? 'badge bg-success border-0 encyclopedia-badge-linked'
            : 'badge bg-warning text-dark border-0 encyclopedia-badge-unlinked';
        badge.title = linked ? `Linked to: ${entry.name}. Click to unlink.` : 'Click to link to encyclopedia';
        if (linked) badge.dataset.encyclopediaName = entry.name;
        else delete badge.dataset.encyclopediaName;
        badge.innerHTML = `
            <i class="bi ${linked ? 'bi-check-circle-fill' : 'bi-exclamation-circle-fill'}"></i>
            <span class="d-none d-xl-inline"> ${linked ? escapeHtml(truncate(entry.name, 15)) : 'Unlinked'}</span>`;
    }

    function renderLine(button, entry) {
        const attrs = `data-dish-id="${escapeHtml(button.dataset.dishId)}" data-dish-name="${escapeHtml(button.dataset.dishName)}"`;
        button.closest('.dish-encyclopedia-link').innerHTML = entry ? `
            <small class="text-muted">
                <i class="bi bi-book"></i> Linked to:
                <a href="/encyclopedia/${encodeURIComponent(entry.slug)}/" class="text-decoration-none"><strong>${escapeHtml(entry.name)}</strong></a>
                <button type="button" class="btn btn-link btn-sm p-0 ms-1 text-danger unlink-dish-btn" ${attrs}
                        data-encyclopedia-name="${escapeHtml(entry.name)}"
                        style="font-size: 0.75rem; text-decoration: none;" title="Unlink encyclopedia entry">
                    <i class="bi bi-x-circle"></i>
                </button>
            </small>` : `
            <button type="button" class="badge bg-secondary border-0 link-dish-btn" ${attrs} style="cursor: pointer;">
                <i class="bi bi-link-45deg"></i> Link to Encyclopedia
            </button>`;
    }

    // entry is the entry to link to, or null to unlink
    async function setLink(button, entry) {
        button.disabled = true;
        try {
            const resp = await fetch(linkUrlFor(button), {
                method: entry ? 'POST' : 'DELETE',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
                body: entry ? JSON.stringify({ encyclopedia_id: entry.id }) : undefined
            });
            const data = await resp.json();
            if (!resp.ok || !data.success) throw new Error(data.error || 'Request failed');
        } catch (err) {
            console.error('Dish link error:', err);
            showToast('Error', `Failed to ${entry ? 'link' : 'unlink'} dish`, 'danger');
            return;
        } finally {
            button.disabled = false;
        }

        if (button.classList.contains('badge') && !button.classList.contains('link-dish-btn')) renderBadge(button, entry);
        else renderLine(button, entry);
        showToast('Success', entry ? `Linked to ${entry.name}` : 'Encyclopedia entry unlinked', 'success');
    }

    document.addEventListener('click', function(e) {
        const link = e.target.closest('.encyclopedia-badge-unlinked, .link-dish-btn');
        if (link) {
            const dishName = link.dataset.dishName;
            EncyclopediaEntryModal.pick({
                title: 'Link Dish to Encyclopedia Entry',
                label: 'Search for dish:',
                subject: dishName,
                suggestFor: dishName,
                prefillName: dishName,
                onPicked: entry => setLink(link, entry)
            });
            return;
        }

        const unlink = e.target.closest('.encyclopedia-badge-linked, .unlink-dish-btn');
        if (unlink && confirm(`Unlink "${unlink.dataset.encyclopediaName}"?`)) setLink(unlink, null);
    });
});
