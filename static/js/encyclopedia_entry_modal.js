// The one modal for finding, creating and editing encyclopedia entries
// (templates/components/encyclopedia_entry_modal.html).
//
//   EncyclopediaEntryModal.open({ entryId, prefillName, onSaved })
//       Entry form. With entryId it edits that entry, otherwise it creates one.
//
//   EncyclopediaEntryModal.pick({ title, label, subject, suggestFor, prefillName,
//                                 allowCreate, filter, onPicked })
//       Search for an entry, or create one, and hand it to onPicked.
//
// Entries reach the callbacks as {id, name, slug}, once the modal has been told to
// close. What happens next (link a dish, reload, ...) is entirely up to the caller.

document.addEventListener('DOMContentLoaded', function() {
    const modalElement = document.getElementById('encyclopediaEntryModal');
    if (!modalElement) return; // Not staff

    const byId = id => document.getElementById(id);
    const urls = modalElement.dataset;
    const modal = new bootstrap.Modal(modalElement);

    const titleEl = byId('encyclopediaEntryModalLabel');
    const pickerView = byId('entryPickerView');
    const formView = byId('entryFormView');
    const pickerSearch = byId('entryPickerSearch');
    const suggestions = byId('entrySuggestions');
    const showFormBtn = byId('entryShowForm');
    const backBtn = byId('entryBackToSearch');
    const saveBtn = byId('entrySaveBtn');
    const useExistingBtn = byId('entryUseExisting');
    const aiPrefillBtn = byId('entryAiPrefillBtn');
    const formError = byId('entryFormError');
    const placeholderNotice = byId('entryPlaceholderNotice');
    const SAVE_LABEL = '<i class="bi bi-check-circle"></i> Save Entry';

    const plainFields = {
        name: byId('entryName'),
        cuisine_type: byId('entryCuisineType'),
        dish_category: byId('entryDishCategory'),
        region: byId('entryRegion')
    };
    const richFields = {
        description: { input: byId('entryDescription'), editor: byId('entryDescriptionEditor'), placeholder: 'Provide a detailed description of this dish...' },
        cultural_significance: { input: byId('entryCulturalSignificance'), editor: byId('entryCulturalSignificanceEditor'), placeholder: 'Describe the cultural importance or traditions...' },
        popular_examples: { input: byId('entryPopularExamples'), editor: byId('entryPopularExamplesEditor'), placeholder: 'List well-known examples or variations...' },
        history: { input: byId('entryHistory'), editor: byId('entryHistoryEditor'), placeholder: 'Describe the historical background...' }
    };
    const similarDishes = createSimilarDishesController({ prefix: 'entry', searchUrl: urls.searchUrl });

    let quills = null;
    let picker = null;      // options of the current pick(), or null when opened as a form
    let form = null;        // {entryId, onSaved} while the form view is showing
    let parent = null;      // {id, name}
    // Bumped whenever the modal closes or changes view, so that a slow response
    // can't write into a form that has since moved on to another entry.
    let session = 0;

    // ---------- entry search lists ----------

    // Descriptions may be rich text; lists show them as plain text
    function plainText(html) {
        return new DOMParser().parseFromString(html, 'text/html').body.textContent;
    }

    function resultHtml(entry) {
        const badge = entry.similarity !== undefined
            ? `<span class="badge bg-success">${Math.round(entry.similarity * 100)}%</span>`
            : (entry.cuisine_type ? `<small class="badge bg-info">${escapeHtml(entry.cuisine_type)}</small>` : '');
        return `
            <button type="button" class="list-group-item list-group-item-action">
                <div class="d-flex w-100 justify-content-between align-items-center">
                    <h6 class="mb-1">${escapeHtml(entry.name)}</h6>
                    ${badge}
                </div>
                ${entry.hierarchy ? `<small class="text-muted"><i class="bi bi-arrow-right-short"></i> ${escapeHtml(entry.hierarchy)}</small>` : ''}
                ${entry.dish_category ? `<small class="badge bg-secondary ms-2">${escapeHtml(entry.dish_category)}</small>` : ''}
                ${entry.description ? `<p class="mb-0 mt-1 small text-muted">${escapeHtml(plainText(entry.description))}</p>` : ''}
            </button>`;
    }

    function renderResults(container, entries, onSelect) {
        container.innerHTML = entries.map(resultHtml).join('');
        [...container.children].forEach((item, i) => item.addEventListener('click', () => onSelect(entries[i])));
    }

    async function getJson(url) {
        const resp = await fetch(url);
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.error || `Request failed (${resp.status})`);
        return data;
    }

    // Debounced, keyboard-navigable search box. Returns {reset}.
    function wireSearch({ input, results, setStatus, filter, onSelect }) {
        const HINT = 'Type at least 2 characters to search';
        let timer = null;
        let latest = 0;
        let active = -1;

        function clear() {
            clearTimeout(timer);
            latest++;
            active = -1;
            results.innerHTML = '';
        }

        function reset() {
            clear();
            input.value = '';
            setStatus(HINT);
        }

        async function search(query) {
            const request = ++latest;
            try {
                const data = await getJson(`${urls.searchUrl}?q=${encodeURIComponent(query)}`);
                if (request !== latest) return;
                const entries = data.results.filter(filter);
                renderResults(results, entries, onSelect);
                setStatus(entries.length ? '' : 'No results found');
            } catch (err) {
                if (request !== latest) return;
                console.error('Encyclopedia search error:', err);
                setStatus('Error performing search');
            }
        }

        input.addEventListener('input', function() {
            clear();
            const query = input.value.trim();
            if (query.length < 2) {
                setStatus(HINT);
                return;
            }
            setStatus('Searching...');
            timer = setTimeout(() => search(query), 300);
        });

        input.addEventListener('keydown', function(e) {
            const items = [...results.children];
            if (e.key === 'Enter') {
                e.preventDefault();
                if (items[active]) items[active].click();
            } else if (items.length && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
                e.preventDefault();
                active = e.key === 'ArrowDown' ? Math.min(active + 1, items.length - 1) : Math.max(active - 1, -1);
                items.forEach((item, i) => item.classList.toggle('active', i === active));
                if (items[active]) items[active].scrollIntoView({ block: 'nearest' });
            }
        });

        return { reset };
    }

    const pickerSearchBox = wireSearch({
        input: pickerSearch,
        results: byId('entryPickerResults'),
        setStatus: text => { byId('entryPickerStatus').textContent = text; },
        filter: entry => !picker || !picker.filter || picker.filter(entry),
        onSelect: entry => picked(entry)
    });

    const parentSearchBox = wireSearch({
        input: byId('entryParentSearch'),
        results: byId('entryParentResults'),
        setStatus: text => { byId('entryParentStatus').textContent = text; },
        filter: entry => !form || String(entry.id) !== String(form.entryId),
        onSelect: entry => setParent(entry)
    });

    // ---------- views ----------

    function show(view, title) {
        session++;
        const isForm = view === formView;
        titleEl.textContent = title;
        pickerView.classList.toggle('d-none', isForm);
        formView.classList.toggle('d-none', !isForm);
        showFormBtn.classList.toggle('d-none', isForm || !picker || picker.allowCreate === false);
        saveBtn.classList.toggle('d-none', !isForm);
        backBtn.classList.toggle('d-none', !picker);
    }

    function focusSoon(target) {
        const current = session;
        setTimeout(() => { if (session === current) target.focus(); }, 200);
    }

    function showPicker() {
        form = null;
        show(pickerView, picker.title);
        focusSoon(pickerSearch);
    }

    async function loadSuggestions(name) {
        suggestions.classList.add('d-none');
        if (!name) return;
        const options = picker;
        try {
            const data = await getJson(`${urls.suggestUrl}?dish_name=${encodeURIComponent(name)}`);
            if (picker !== options) return;
            const entries = data.suggestions.filter(entry => !options.filter || options.filter(entry));
            renderResults(byId('entrySuggestionResults'), entries, entry => picked(entry));
            suggestions.classList.toggle('d-none', entries.length === 0);
        } catch (err) {
            console.error('Suggestion loading error:', err);
        }
    }

    function pick(options) {
        picker = options;
        byId('entryPickerLabel').textContent = options.label || 'Search for an entry';
        byId('entryPickerSubject').textContent = options.subject || '';
        pickerSearchBox.reset();
        showPicker();
        loadSuggestions((options.suggestFor || '').trim());
        modal.show();
    }

    function picked(entry) {
        const { onPicked } = picker;
        modal.hide();
        onPicked({ id: entry.id, name: entry.name, slug: entry.slug });
    }

    // ---------- form ----------

    function initQuills() {
        if (quills) return;
        quills = {};
        Object.entries(richFields).forEach(([key, field]) => {
            quills[key] = initQuillEditor(field.editor, field.input, { placeholder: field.placeholder });
        });
    }

    function setField(key, value) {
        if (plainFields[key]) plainFields[key].value = value || '';
        else if (quills[key]) setQuillContentFromRtf(quills[key], value);
    }

    function setParent(entry) {
        parent = entry ? { id: entry.id, name: entry.name } : null;
        byId('entrySelectedParentName').textContent = parent ? parent.name : '';
        byId('entrySelectedParent').classList.toggle('d-none', !parent);
        byId('entryParentPicker').classList.toggle('d-none', Boolean(parent));
        parentSearchBox.reset();
    }

    function showFormError(message) {
        formError.textContent = message;
        formError.style.display = message ? 'block' : 'none';
        useExistingBtn.classList.add('d-none');
        if (message) formError.scrollIntoView({ block: 'nearest' });
    }

    function setBusy(busy, label) {
        saveBtn.disabled = busy;
        aiPrefillBtn.disabled = busy;
        backBtn.disabled = busy;
        saveBtn.innerHTML = label ? `<span class="spinner-border spinner-border-sm me-2"></span>${label}` : SAVE_LABEL;
    }

    async function showForm({ entryId = null, prefillName = '', onSaved }) {
        form = { entryId, onSaved };
        show(formView, entryId ? 'Edit Encyclopedia Entry' : 'New Encyclopedia Entry');
        initQuills();
        [...Object.keys(plainFields), ...Object.keys(richFields)].forEach(key => setField(key, ''));
        setField('name', prefillName);
        setParent(null);
        similarDishes.reset();
        placeholderNotice.classList.add('d-none');
        showFormError('');
        setBusy(false);

        if (entryId) {
            await loadEntry(entryId);
        } else {
            focusSoon(prefillName ? quills.description : plainFields.name);
        }
    }

    async function loadEntry(entryId) {
        const current = session;
        setBusy(true, 'Loading...');
        try {
            const { entry } = await getJson(editUrl(entryId));
            if (session !== current) return;
            [...Object.keys(plainFields), ...Object.keys(richFields)].forEach(key => setField(key, entry[key]));
            setParent(entry.parent);
            entry.similar_dishes.forEach(d => similarDishes.addRow({ id: String(d.id), name: d.name, linked: true }));
            placeholderNotice.classList.toggle('d-none', !entry.is_placeholder);
            setBusy(false);
        } catch (err) {
            if (session !== current) return;
            console.error('Failed to load entry:', err);
            // Leave saving disabled: the blank form would overwrite the entry.
            setBusy(true);
            showFormError('Failed to load entry. Please close this and try again.');
        }
    }

    function editUrl(entryId) {
        return urls.editUrl.replace('/0/', `/${entryId}/`);
    }

    async function save() {
        const data = {};
        Object.entries(plainFields).forEach(([key, input]) => { data[key] = input.value.trim(); });
        Object.entries(richFields).forEach(([key, field]) => { data[key] = field.input.value.trim(); });
        if (!data.name || !data.description) {
            showFormError('Name and Description are required.');
            return;
        }
        data.parent_id = parent ? parent.id : null;

        const current = session;
        const { entryId, onSaved } = form;
        showFormError('');
        setBusy(true, 'Saving...');
        try {
            // Creates placeholders for any similar dishes that don't exist yet
            data.similar_dishes_ids = await similarDishes.resolveIds(getCsrfToken());
            if (session !== current) return;

            const resp = await fetch(entryId ? editUrl(entryId) : urls.createUrl, {
                method: entryId ? 'PATCH' : 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
                body: JSON.stringify(data)
            });
            const result = await resp.json().catch(() => ({}));
            if (resp.ok && result.success) {
                if (session === current) modal.hide();
                onSaved(result.encyclopedia);
                return;
            }
            if (session !== current) return;
            showFormError(result.error || 'Failed to save entry.');
            if (picker && result.existing_entry) offerExisting(result.existing_entry);
        } catch (err) {
            if (session !== current) return;
            console.error('Save error:', err);
            showFormError(err.message || 'Failed to save entry. Please try again.');
        }
        setBusy(false);
    }

    function offerExisting(entry) {
        useExistingBtn.textContent = `Use existing “${entry.name}”`;
        useExistingBtn.onclick = () => picked(entry);
        useExistingBtn.classList.toggle('d-none', Boolean(picker.filter && !picker.filter(entry)));
        useExistingBtn.scrollIntoView({ block: 'center' });
    }

    let prefillSession = null;
    const whilePrefillCurrent = fn => value => { if (session === prefillSession) return fn(value); };
    const prefillSetters = {
        similar_dishes_globally: whilePrefillCurrent(async value => {
            const names = value.split(',').map(s => s.trim()).filter(Boolean);
            const rows = await Promise.all(names.map(similarDishes.resolveExactMatch));
            if (session === prefillSession) rows.forEach(similarDishes.addRow);
        })
    };
    [...Object.keys(plainFields), ...Object.keys(richFields)].forEach(key => {
        prefillSetters[key] = whilePrefillCurrent(value => setField(key, value));
    });
    wireEncyclopediaAiPrefill({
        button: aiPrefillBtn,
        waitNotice: byId('entryAiWaitNotice'),
        errorEl: formError,
        prefillUrl: urls.aiPrefillUrl,
        getDishName: () => {
            prefillSession = session;
            return plainFields.name.value.trim();
        },
        setField: prefillSetters
    });

    // ---------- events ----------

    showFormBtn.addEventListener('click', () => showForm({
        prefillName: picker.prefillName || pickerSearch.value.trim(),
        onSaved: picker.onPicked
    }));
    backBtn.addEventListener('click', showPicker);
    saveBtn.addEventListener('click', save);
    byId('entryClearParent').addEventListener('click', () => setParent(null));
    // Enter in a text field must not submit the page
    byId('entryForm').addEventListener('submit', e => e.preventDefault());

    modalElement.addEventListener('hide.bs.modal', function() { session++; });

    window.EncyclopediaEntryModal = {
        pick,
        open: function(options) {
            picker = null;
            showForm(options);
            modal.show();
        }
    };
});
