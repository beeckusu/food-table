// Debounced restaurant / food festival search box for the review modal.
//   noun:      'restaurant' or 'food festival', used in messages
//   describe:  result => {location, count}, extra details shown with each result
//   onInput:   called on every keystroke, before searching (the old pick is now stale)
//   onSelect:  called with the chosen result; the box already shows its name
function wireReviewSearch({ input, results, status, url, noun, describe, onInput, onSelect }) {
    let timer = null;
    let latest = 0;

    function hide() {
        results.style.display = 'none';
    }

    function select(item) {
        input.value = item.name;
        hide();
        results.innerHTML = '';
        status.textContent = '';
        onSelect(item);
    }

    function render(items) {
        results.innerHTML = '';
        if (items.length === 0) {
            status.textContent = `No ${noun}s found. Use "New ${noun}" below to add one.`;
            hide();
            return;
        }
        status.textContent = `${items.length} ${noun}(s) found`;
        results.style.display = 'block';
        items.forEach(item => {
            const { location, count } = describe(item);
            const link = document.createElement('a');
            link.className = 'list-group-item list-group-item-action';
            link.href = '#';
            link.innerHTML = `
                <div class="d-flex justify-content-between align-items-start">
                    <div>
                        <strong>${escapeHtml(item.name)}</strong>
                        ${location ? `<br><small class="text-muted">${escapeHtml(location)}</small>` : ''}
                    </div>
                    <span class="badge bg-secondary">${escapeHtml(count)}</span>
                </div>
            `;
            link.addEventListener('click', e => {
                e.preventDefault();
                select(item);
            });
            results.appendChild(link);
        });
    }

    input.addEventListener('input', function() {
        clearTimeout(timer);
        const request = ++latest; // a slower, older search must not replace newer results
        const query = this.value.trim();
        onInput();

        if (query.length < 2) {
            hide();
            results.innerHTML = '';
            status.textContent = query.length === 1 ? 'Type at least 2 characters to search' : '';
            return;
        }

        status.textContent = 'Searching...';
        timer = setTimeout(() => {
            fetch(`${url}?q=${encodeURIComponent(query)}`)
                .then(response => response.json())
                .then(data => { if (request === latest) render(data.results || []); })
                .catch(error => {
                    if (request !== latest) return;
                    console.error(`Search error (${noun}):`, error);
                    status.textContent = `Error searching ${noun}s`;
                    hide();
                });
        }, 300);
    });

    input.addEventListener('keydown', e => { if (e.key === 'Escape') hide(); });
    document.addEventListener('click', e => {
        if (!input.contains(e.target) && !results.contains(e.target)) hide();
    });
}

function wireRestaurantSearch(options) {
    wireReviewSearch({
        url: '/api/restaurants/search/',
        noun: 'restaurant',
        describe: r => ({ location: [r.city, r.province].filter(Boolean).join(', '), count: `${r.visit_count} visit(s)` }),
        ...options
    });
}
