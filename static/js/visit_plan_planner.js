// Visit plan planner page (templates/visit_plan/planner.html).
// Reads window.PLANNER_CONFIG and the planner-restaurants / planner-initial JSON blocks.
(function () {
    var M = window.VisitPlanMap;
    var SAVE_URL = window.PLANNER_CONFIG.saveUrl;
    var DISHES_URL_TEMPLATE = window.PLANNER_CONFIG.dishesUrlTemplate;
    var MAPS_API_KEY = window.PLANNER_CONFIG.mapsApiKey;
    var MAX_CANDIDATES = 150;

    var restaurants = JSON.parse(document.getElementById('planner-restaurants').textContent);
    var initial = JSON.parse(document.getElementById('planner-initial').textContent);
    var byId = {};
    restaurants.forEach(function (r) { byId[r.id] = r; });

    // Plan state: ordered stops of {restaurant_id, notes}
    var stops = initial.stops.filter(function (s) { return byId[s.restaurant_id]; });
    var dirty = false;

    var nameInput = document.getElementById('plan-name');
    var dateInput = document.getElementById('plan-date');
    var notesInput = document.getElementById('plan-notes');
    var stopsList = document.getElementById('stops-list');
    var candidateList = document.getElementById('candidate-list');
    var searchInput = document.getElementById('candidate-search');
    var statusSelect = document.getElementById('candidate-status');
    var citySelect = document.getElementById('candidate-city');
    var sortSelect = document.getElementById('candidate-sort');
    var tagList = document.getElementById('tag-list');
    var tagOnlyToggle = document.getElementById('tag-only');
    var inViewToggle = document.getElementById('candidate-in-view');
    var saveBtn = document.getElementById('save-btn');
    var saveError = document.getElementById('save-error');
    var saveStatus = document.getElementById('save-status');

    nameInput.value = initial.name;
    dateInput.value = initial.planned_date;
    notesInput.value = initial.notes;

    // ---- helpers -------------------------------------------------------
    function h(tag, attrs, children) {
        var el = document.createElement(tag);
        Object.keys(attrs || {}).forEach(function (k) {
            if (k === 'text') el.textContent = attrs[k];
            else if (k === 'class') el.className = attrs[k];
            else if (k.slice(0, 2) === 'on') el.addEventListener(k.slice(2), attrs[k]);
            else el.setAttribute(k, attrs[k]);
        });
        (children || []).forEach(function (c) { if (c) el.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
        return el;
    }

    function normalize(s) {
        return (s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
    }

    // ---- tags: user-defined colour rules, first match wins ---------------
    // Each condition reads one number off a place; places without a value never match.
    var CONDITIONS = {
        status: {
            label: 'Status', value: 'wishlist', op: 'eq', ops: ['eq', 'neq'],
            options: [['wishlist', 'Want to Go'], ['visited', 'Been There']],
            get: function (r) { return r.visited ? 'visited' : 'wishlist'; },
        },
        best_rating: { label: 'Best review rating', hint: '0–100', min: 0, max: 100, step: 1, value: 90, get: function (r) { return r.best_rating; } },
        avg_rating: { label: 'Average review rating', hint: '0–100', min: 0, max: 100, step: 1, value: 80, get: function (r) { return r.avg_rating; } },
        review_count: { label: 'Number of reviews', min: 0, step: 1, value: 2, get: function (r) { return r.review_count; } },
        max_excitement: { label: 'Top dish anticipation', hint: '1–10', min: 1, max: 10, step: 1, value: 8, get: function (r) { return r.max_excitement; } },
        avg_excitement: { label: 'Average dish anticipation', hint: '1–10', min: 1, max: 10, step: 0.5, value: 7, get: function (r) { return r.avg_excitement; } },
        anticipated_count: { label: 'Dishes on wishlist', min: 0, step: 1, value: 3, get: function (r) { return r.anticipated_count; } },
        distance: {
            label: 'Distance from last stop', hint: 'km', min: 0, step: 0.1, value: 1, op: 'lte',
            get: function (r) {
                var anchor = lastLocatedStop();
                return anchor && M.hasCoords(r) ? M.haversineKm(anchor, r) : null;
            },
        },
    };
    var OPS = {
        gte: { label: '≥', test: function (a, b) { return a >= b; } },
        lte: { label: '≤', test: function (a, b) { return a <= b; } },
        eq: { label: '=', test: function (a, b) { return a === b; } },
        neq: { label: '≠', test: function (a, b) { return a !== b; } },
    };
    var NUMERIC_OPS = ['gte', 'lte', 'eq'];

    function allowedOps(cond) { return cond.ops || NUMERIC_OPS; }

    function opLabel(cond, op) {
        if (cond.options) return op === 'eq' ? 'is' : 'is not';
        return OPS[op].label;
    }

    function valueLabel(cond, value) {
        if (!cond.options) return String(value) + (cond.hint === 'km' ? ' km' : '');
        var match = cond.options.filter(function (o) { return o[0] === value; })[0];
        return match ? match[1] : String(value);
    }

    function validValue(cond, value) {
        if (cond.options) return cond.options.some(function (o) { return o[0] === value; });
        return typeof value === 'number' && isFinite(value);
    }
    var TAG_PALETTE = ['#dc3545', '#ffc107', '#6f42c1', '#fd7e14', '#20c997', '#d63384'];
    var UNTAGGED_COLOR = '#adb5bd';
    var TAG_STORAGE_KEY = 'visitPlanner.tags.v2';
    var DEFAULT_TAGS = [
        { color: '#198754', condition: 'status', op: 'eq', value: 'wishlist' },
        { color: '#0d6efd', condition: 'status', op: 'eq', value: 'visited' },
    ];

    function loadTags() {
        var stored = null;
        try { stored = JSON.parse(localStorage.getItem(TAG_STORAGE_KEY)); } catch (e) { /* storage unavailable */ }
        if (!Array.isArray(stored)) return DEFAULT_TAGS.map(function (t) { return Object.assign({}, t); });
        return stored.filter(function (t) {
            var cond = t && CONDITIONS[t.condition];
            return cond && allowedOps(cond).indexOf(t.op) !== -1 && validValue(cond, t.value) && /^#[0-9a-f]{6}$/i.test(t.color);
        });
    }

    function saveTags() {
        try { localStorage.setItem(TAG_STORAGE_KEY, JSON.stringify(tags)); } catch (e) { /* storage unavailable */ }
    }

    var tags = loadTags();

    function tagMatches(tag, r) {
        var v = CONDITIONS[tag.condition].get(r);
        return v !== null && v !== undefined && OPS[tag.op].test(v, tag.value);
    }

    function tagIndex(r) {
        for (var i = 0; i < tags.length; i++) if (tagMatches(tags[i], r)) return i;
        return -1;
    }

    function tagLabel(tag) {
        var c = CONDITIONS[tag.condition];
        return c.label + ' ' + opLabel(c, tag.op) + ' ' + valueLabel(c, tag.value);
    }

    function placeColor(r) {
        if (!tags.length) return r.visited ? '#0d6efd' : '#198754';
        var i = tagIndex(r);
        return i === -1 ? UNTAGGED_COLOR : tags[i].color;
    }

    function ratingText(r) {
        if (!r.review_count) return '';
        if (r.review_count === 1) return String(r.best_rating);
        return r.best_rating + ' best · ' + r.avg_rating + ' avg (' + r.review_count + ' reviews)';
    }

    function locationText(r) {
        if (r.is_pop_up) return 'Pop-up';
        return [r.street_address, r.city].filter(Boolean).join(', ');
    }

    function markDirty() {
        dirty = true;
        saveStatus.textContent = 'Unsaved changes';
    }

    function stopIndex(restaurantId) {
        for (var i = 0; i < stops.length; i++) if (stops[i].restaurant_id === restaurantId) return i;
        return -1;
    }

    function stopPlaces() {
        return stops.map(function (s) { return Object.assign({}, byId[s.restaurant_id], { notes: s.notes }); });
    }

    // ---- plan mutations ------------------------------------------------
    function addStop(id) {
        if (stopIndex(id) !== -1) return;
        stops.push({ restaurant_id: id, notes: '' });
        markDirty();
        refresh();
    }

    function removeStop(i) {
        stops.splice(i, 1);
        markDirty();
        refresh();
    }

    function moveStop(from, to) {
        if (to < 0 || to >= stops.length || from === to) return;
        var item = stops.splice(from, 1)[0];
        stops.splice(to, 0, item);
        markDirty();
        refresh();
    }

    // ---- stops list ----------------------------------------------------
    var dragFrom = null;

    function renderStops() {
        stopsList.innerHTML = '';
        document.getElementById('stop-count').textContent = stops.length;
        document.getElementById('rail-stop-count').textContent = stops.length;
        document.getElementById('stops-empty').classList.toggle('d-none', stops.length > 0);
        var km = M.routeDistanceKm(stopPlaces());
        document.getElementById('stop-distance').textContent = km > 0 ? '~' + M.formatKm(km) + ' total' : '';

        stops.forEach(function (stop, i) {
            var r = byId[stop.restaurant_id];
            var notesField = h('input', {
                type: 'text', class: 'form-control form-control-sm mt-1', maxlength: '500',
                placeholder: 'Note (what to order, timing...)',
                oninput: function () { stop.notes = this.value; markDirty(); },
            });
            notesField.value = stop.notes;

            var li = h('li', { class: 'stop-row border rounded p-2 mb-2', draggable: 'true' }, [
                h('div', { class: 'd-flex align-items-start gap-2' }, [
                    h('span', { class: 'stop-num mt-1', text: String(i + 1) }),
                    h('div', { class: 'flex-grow-1 min-w-0' }, [
                        h('a', {
                            href: '#', class: 'fw-semibold small text-decoration-none text-body d-block text-truncate', text: r.name,
                            onclick: function (e) { e.preventDefault(); focusPlace(r.id); },
                        }),
                        h('div', { class: 'text-muted text-truncate', style: 'font-size:.75em', text: locationText(r) || ' ' }),
                        M.hasCoords(r) ? null : h('div', { class: 'text-warning', style: 'font-size:.75em' }, [h('i', { class: 'bi bi-geo' }), ' No location — not on map']),
                    ]),
                    h('div', { class: 'btn-group btn-group-sm flex-shrink-0' }, [
                        h('button', { type: 'button', class: 'btn btn-outline-secondary', title: 'Move up', onclick: function () { moveStop(i, i - 1); } }, [h('i', { class: 'bi bi-chevron-up' })]),
                        h('button', { type: 'button', class: 'btn btn-outline-secondary', title: 'Move down', onclick: function () { moveStop(i, i + 1); } }, [h('i', { class: 'bi bi-chevron-down' })]),
                        h('button', { type: 'button', class: 'btn btn-outline-danger', title: 'Remove', onclick: function () { removeStop(i); } }, [h('i', { class: 'bi bi-x-lg' })]),
                    ]),
                ]),
                notesField,
            ]);
            if (i === 0) li.querySelector('[title="Move up"]').disabled = true;
            if (i === stops.length - 1) li.querySelector('[title="Move down"]').disabled = true;

            li.addEventListener('dragstart', function (e) {
                if (e.target.tagName === 'INPUT') { e.preventDefault(); return; }
                dragFrom = i;
                li.classList.add('dragging');
                e.dataTransfer.effectAllowed = 'move';
            });
            li.addEventListener('dragend', function () {
                dragFrom = null;
                li.classList.remove('dragging');
                stopsList.querySelectorAll('.drop-target').forEach(function (el) { el.classList.remove('drop-target'); });
            });
            li.addEventListener('dragover', function (e) {
                if (dragFrom === null) return;
                e.preventDefault();
                li.classList.add('drop-target');
            });
            li.addEventListener('dragleave', function () { li.classList.remove('drop-target'); });
            li.addEventListener('drop', function (e) {
                e.preventDefault();
                if (dragFrom !== null) moveStop(dragFrom, i);
            });
            stopsList.appendChild(li);
        });
    }

    // ---- candidates ----------------------------------------------------
    (function buildCityOptions() {
        var seen = {};
        restaurants.forEach(function (r) {
            var key = normalize(r.city);
            if (!key) return;
            if (!seen[key]) seen[key] = { label: r.city.trim(), count: 0 };
            seen[key].count++;
        });
        Object.keys(seen).sort().forEach(function (key) {
            citySelect.appendChild(h('option', { value: key, text: seen[key].label + ' (' + seen[key].count + ')' }));
        });
    }());

    function matchesFilters(r) {
        var status = statusSelect.value;
        if (status === 'wishlist' && r.visited) return false;
        if (status === 'visited' && !r.visited) return false;
        if (citySelect.value && normalize(r.city) !== citySelect.value) return false;
        if (tagOnlyToggle.checked && tags.length && tagIndex(r) === -1) return false;
        var q = normalize(searchInput.value);
        if (q && normalize([r.name, r.street_address, r.city, r.country].join(' ')).indexOf(q) === -1) return false;
        return true;
    }

    function inMapView(r) {
        if (!map) return true;  // map still loading or unavailable: don't hide everything
        if (!M.hasCoords(r)) return false;
        var bounds = map.getBounds();
        return bounds ? bounds.contains({ lat: r.lat, lng: r.lng }) : true;
    }

    function lastLocatedStop() {
        for (var i = stops.length - 1; i >= 0; i--) {
            var r = byId[stops[i].restaurant_id];
            if (M.hasCoords(r)) return r;
        }
        return null;
    }

    function filteredCandidates() {
        return restaurants.filter(function (r) {
            if (stopIndex(r.id) !== -1) return false;
            if (!matchesFilters(r)) return false;
            if (inViewToggle.checked && !inMapView(r)) return false;
            return true;
        });
    }

    // Sort option -> fields compared in order (primary, then tie-breakers)
    var SORT_KEYS = {
        excitement: ['max_excitement', 'avg_excitement'],
        avg_excitement: ['avg_excitement', 'max_excitement'],
        rating: ['best_rating', 'avg_rating'],
        avg_rating: ['avg_rating', 'best_rating'],
    };

    function renderCandidates() {
        var list = filteredCandidates();
        var anchor = lastLocatedStop();
        var distances = {};
        var sort = sortSelect.value;
        if (sort === 'nearby' && anchor) {
            list.forEach(function (r) { distances[r.id] = M.hasCoords(r) ? M.haversineKm(anchor, r) : Infinity; });
            list.sort(function (a, b) { return distances[a.id] - distances[b.id]; });
        } else if (SORT_KEYS[sort]) {
            // Highest first on each key in turn; places without a value go last
            var keys = SORT_KEYS[sort];
            list.sort(function (a, b) {
                for (var k = 0; k < keys.length; k++) {
                    var av = a[keys[k]], bv = b[keys[k]];
                    var an = av === null || av === undefined, bn = bv === null || bv === undefined;
                    if (an !== bn) return an ? 1 : -1;
                    if (!an && av !== bv) return bv - av;
                }
                return a.name.localeCompare(b.name);
            });
        }

        candidateList.innerHTML = '';
        var summary = list.length + ' place' + (list.length === 1 ? '' : 's');
        if (sort === 'nearby' && !anchor) summary += ' · add a located stop to sort by distance';
        if (list.length > MAX_CANDIDATES) summary += ' · showing first ' + MAX_CANDIDATES;
        document.getElementById('candidate-summary').textContent = summary;

        list.slice(0, MAX_CANDIDATES).forEach(function (r) {
            var meta = [];
            var loc = locationText(r);
            if (loc) meta.push(loc);
            if (distances[r.id] !== undefined && distances[r.id] !== Infinity) meta.push(M.formatKm(distances[r.id]) + ' away');
            if (!M.hasCoords(r) && !r.is_pop_up) meta.push('no location');

            candidateList.appendChild(h('li', { class: 'candidate-row d-flex align-items-center gap-2 py-1 px-1 rounded', 'data-id': String(r.id) }, [
                h('span', { class: 'place-dot', style: 'background:' + placeColor(r) }),
                h('div', { class: 'flex-grow-1 min-w-0', style: 'cursor:pointer', onclick: function () { focusPlace(r.id); } }, [
                    h('div', { class: 'small fw-medium text-truncate', text: r.name }),
                    meta.length ? h('div', { class: 'text-muted text-truncate', style: 'font-size:.75em', text: meta.join(' · ') }) : null,
                ]),
                // Show the average when sorting by it, so the order is readable from the list
                r.max_excitement ? h('span', {
                    class: 'small text-muted flex-shrink-0',
                    title: sort === 'avg_excitement' ? 'Average dish anticipation' : 'Top dish anticipation',
                }, [h('i', { class: 'bi bi-fire text-danger' }), ' ' + (sort === 'avg_excitement' ? r.avg_excitement : r.max_excitement)]) : null,
                r.review_count ? h('span', { class: 'small text-muted flex-shrink-0', title: 'Review rating: ' + ratingText(r) }, [
                    h('i', { class: 'bi bi-star-fill text-warning' }),
                    ' ' + (sort === 'avg_rating' ? r.avg_rating : r.best_rating),
                ]) : null,
                h('button', {
                    type: 'button', class: 'btn btn-sm btn-outline-primary flex-shrink-0', title: 'Add to plan',
                    onclick: function () { addStop(r.id); },
                }, [h('i', { class: 'bi bi-plus-lg' })]),
            ]));
        });
    }

    // ---- tag editor ----------------------------------------------------
    function tagsChanged(rebuildEditor) {
        saveTags();
        if (rebuildEditor) renderTagEditor();
        renderLegend();
        renderCandidates();
        renderMap();
    }

    function renderTagEditor() {
        tagList.innerHTML = '';
        document.getElementById('tag-empty').classList.toggle('d-none', tags.length > 0);
        document.getElementById('tag-footer').classList.toggle('d-none', tags.length === 0);

        tags.forEach(function (tag, i) {
            var cond = CONDITIONS[tag.condition];

            var colorInput = h('input', {
                type: 'color', class: 'form-control form-control-color', title: 'Tag colour', 'aria-label': 'Tag colour',
                oninput: function () { tag.color = this.value; tagsChanged(false); },
            });
            colorInput.value = tag.color;

            var condSelect = h('select', {
                class: 'form-select form-select-sm', 'aria-label': 'Condition',
                onchange: function () {
                    tag.condition = this.value;
                    var c = CONDITIONS[tag.condition];
                    tag.op = c.op || 'gte';
                    tag.value = c.value;
                    tagsChanged(true);
                },
            }, Object.keys(CONDITIONS).map(function (key) {
                return h('option', { value: key, text: CONDITIONS[key].label });
            }));
            condSelect.value = tag.condition;

            var opSelect = h('select', {
                class: 'form-select form-select-sm w-auto', 'aria-label': 'Comparison',
                onchange: function () { tag.op = this.value; tagsChanged(false); },
            }, allowedOps(cond).map(function (key) { return h('option', { value: key, text: opLabel(cond, key) }); }));
            opSelect.value = tag.op;

            var valueInput;
            if (cond.options) {
                valueInput = h('select', {
                    class: 'form-select form-select-sm w-auto', 'aria-label': 'Value',
                    onchange: function () { tag.value = this.value; tagsChanged(false); },
                }, cond.options.map(function (o) { return h('option', { value: o[0], text: o[1] }); }));
                valueInput.value = tag.value;
            } else {
                var valueAttrs = {
                    type: 'number', class: 'form-control form-control-sm tag-value', step: String(cond.step), 'aria-label': 'Value',
                    oninput: function () {
                        var v = parseFloat(this.value);
                        if (isNaN(v)) return;
                        tag.value = v;
                        tagsChanged(false);
                    },
                };
                if (cond.min !== undefined) valueAttrs.min = String(cond.min);
                if (cond.max !== undefined) valueAttrs.max = String(cond.max);
                valueInput = h('input', valueAttrs);
                valueInput.value = tag.value;
            }

            var handle = h('span', { class: 'tag-handle text-muted', title: 'Drag to reorder' }, [h('i', { class: 'bi bi-grip-vertical' })]);
            var upBtn = h('button', { type: 'button', class: 'btn btn-outline-secondary', title: 'Move up', onclick: function () { moveTag(i, i - 1); } }, [h('i', { class: 'bi bi-chevron-up' })]);
            var downBtn = h('button', { type: 'button', class: 'btn btn-outline-secondary', title: 'Move down', onclick: function () { moveTag(i, i + 1); } }, [h('i', { class: 'bi bi-chevron-down' })]);
            upBtn.disabled = i === 0;
            downBtn.disabled = i === tags.length - 1;

            var row = h('div', { class: 'tag-row mb-2' }, [
                h('div', { class: 'd-flex gap-1 align-items-center' }, [handle, colorInput, condSelect]),
                h('div', { class: 'd-flex flex-wrap gap-1 align-items-center mt-1', style: 'padding-left:1.25rem' }, [
                    opSelect,
                    valueInput,
                    cond.hint ? h('span', { class: 'small text-muted', text: cond.hint }) : null,
                    h('div', { class: 'btn-group btn-group-sm ms-auto' }, [
                        upBtn,
                        downBtn,
                        h('button', {
                            type: 'button', class: 'btn btn-outline-danger', title: 'Remove tag',
                            onclick: function () { tags.splice(i, 1); tagsChanged(true); },
                        }, [h('i', { class: 'bi bi-x-lg' })]),
                    ]),
                ]),
            ]);

            // Only the grip starts a drag, so the selects and inputs keep working normally
            handle.addEventListener('mousedown', function () {
                row.draggable = true;
                // A click on the grip without dragging must not leave the row draggable
                document.addEventListener('mouseup', function () { if (tagDragFrom === null) row.draggable = false; }, { once: true });
            });
            row.addEventListener('dragstart', function (e) {
                tagDragFrom = i;
                row.classList.add('dragging');
                e.dataTransfer.effectAllowed = 'move';
                e.dataTransfer.setData('text/plain', '');
            });
            row.addEventListener('dragend', function () {
                tagDragFrom = null;
                row.draggable = false;
                row.classList.remove('dragging');
                tagList.querySelectorAll('.drop-target').forEach(function (el) { el.classList.remove('drop-target'); });
            });
            row.addEventListener('dragover', function (e) {
                if (tagDragFrom === null) return;
                e.preventDefault();
                row.classList.add('drop-target');
            });
            row.addEventListener('dragleave', function () { row.classList.remove('drop-target'); });
            row.addEventListener('drop', function (e) {
                e.preventDefault();
                if (tagDragFrom !== null) moveTag(tagDragFrom, i);
            });
            tagList.appendChild(row);
        });
    }

    var tagDragFrom = null;

    function moveTag(from, to) {
        if (to < 0 || to >= tags.length || from === to) return;
        tags.splice(to, 0, tags.splice(from, 1)[0]);
        tagsChanged(true);
    }

    function renderLegend() {
        var legend = document.getElementById('map-legend');
        legend.querySelectorAll('[data-legend="status"]').forEach(function (el) { el.classList.toggle('d-none', tags.length > 0); });
        legend.querySelectorAll('[data-legend="tag"]').forEach(function (el) { el.remove(); });
        if (!tags.length) return;
        tags.forEach(function (tag) {
            legend.appendChild(h('span', { 'data-legend': 'tag' }, [h('span', { class: 'place-dot', style: 'background:' + tag.color }), ' ' + tagLabel(tag)]));
        });
        legend.appendChild(h('span', { 'data-legend': 'tag' }, [h('span', { class: 'place-dot', style: 'background:' + UNTAGGED_COLOR }), ' Untagged']));
    }

    // ---- map -----------------------------------------------------------
    var map = null;
    var info = null;
    var route = null;
    var candidateMarkers = {};

    function infoContent(r, stopIdx) {
        var children = [
            h('div', { class: 'fw-semibold', text: (stopIdx !== -1 ? (stopIdx + 1) + '. ' : '') + r.name }),
        ];
        var loc = locationText(r);
        if (loc) children.push(h('div', { class: 'small text-muted', text: loc }));
        var badges = [h('span', { class: 'badge ' + (r.visited ? 'bg-success' : 'bg-primary'), text: r.visited ? 'Been There' : 'Want to Go' })];
        if (r.max_excitement) badges.push(h('span', { class: 'small text-muted' }, [h('i', { class: 'bi bi-fire text-danger' }), ' ' + r.max_excitement + '/10']));
        if (r.review_count) badges.push(h('span', { class: 'small text-muted', title: 'Review rating (0-100)' }, [h('i', { class: 'bi bi-star-fill text-warning' }), ' ' + ratingText(r)]));
        children.push(h('div', { class: 'd-flex gap-2 align-items-center my-1' }, badges));
        var actions = [h('a', { href: r.url, target: '_blank', rel: 'noopener', class: 'btn btn-sm btn-link px-0', text: 'Details' })];
        if (stopIdx === -1) {
            actions.unshift(h('button', {
                type: 'button', class: 'btn btn-sm btn-primary',
                onclick: function () { addStop(r.id); info.close(); },
            }, [h('i', { class: 'bi bi-plus-lg' }), ' Add as stop ' + (stops.length + 1)]));
        } else {
            actions.unshift(h('button', {
                type: 'button', class: 'btn btn-sm btn-outline-danger',
                onclick: function () { removeStop(stopIndex(r.id)); info.close(); },
            }, [h('i', { class: 'bi bi-x-lg' }), ' Remove']));
        }
        children.push(dishesSection(r.id));
        children.push(h('div', { class: 'd-flex gap-2 align-items-center mt-1' }, actions));
        return h('div', { style: 'min-width:220px;max-width:300px' }, children);
    }

    // ---- dishes in the popover, fetched once per place ------------------
    var dishCache = {};

    function dishesUrl(id) { return DISHES_URL_TEMPLATE.replace(/\/0\/dishes\/$/, '/' + id + '/dishes/'); }

    function fetchDishes(id) {
        if (!dishCache[id]) {
            dishCache[id] = fetch(dishesUrl(id), { headers: { Accept: 'application/json' } })
                .then(function (resp) {
                    if (!resp.ok) throw new Error('HTTP ' + resp.status);
                    return resp.json();
                })
                .catch(function (err) { delete dishCache[id]; throw err; });
        }
        return dishCache[id];
    }

    function dishRow(name, score, title) {
        return h('li', {}, [
            h('span', { text: name }),
            score ? h('span', { class: 'dish-score', title: title || '' }, score) : null,
        ]);
    }

    function renderDishes(box, data) {
        box.innerHTML = '';
        if (!data.want.length && !data.had.length) {
            box.appendChild(h('div', { class: 'text-muted', text: 'No dishes recorded yet.' }));
            return;
        }
        if (data.want.length) {
            box.appendChild(h('h3', { text: 'Want to try' }));
            box.appendChild(h('ul', { class: 'list-unstyled mb-0' }, data.want.map(function (d) {
                return dishRow(d.name, d.excitement ? [h('i', { class: 'bi bi-fire text-danger' }), ' ' + d.excitement + '/10'] : null, 'Anticipation');
            })));
        }
        if (data.had.length) {
            box.appendChild(h('h3', { text: 'Had' }));
            box.appendChild(h('ul', { class: 'list-unstyled mb-0' }, data.had.map(function (d) {
                var score = null;
                var title = 'Dish rating (0-100)';
                if (d.best_rating !== null) {
                    var text = ' ' + d.best_rating;
                    if (d.times > 1 && d.avg_rating !== d.best_rating) {
                        text += ' (avg ' + d.avg_rating + ')';
                    }
                    if (d.times > 1) title = 'Best of ' + d.times + ' ratings; average ' + d.avg_rating;
                    score = [h('i', { class: 'bi bi-star-fill text-warning' }), text];
                }
                return dishRow(d.name, score, title);
            })));
        }
    }

    function dishesSection(id) {
        var box = h('div', { class: 'popover-dishes border-top mt-1 pt-1' }, [
            h('div', { class: 'text-muted' }, [h('span', { class: 'spinner-border spinner-border-sm me-1' }), 'Loading dishes…']),
        ]);
        fetchDishes(id).then(function (data) { renderDishes(box, data); }).catch(function () {
            box.innerHTML = '';
            box.appendChild(h('div', { class: 'text-danger', text: 'Could not load dishes.' }));
        });
        return box;
    }

    function focusPlace(id) {
        var r = byId[id];
        candidateList.querySelectorAll('.focused').forEach(function (el) { el.classList.remove('focused'); });
        var row = candidateList.querySelector('[data-id="' + id + '"]');
        if (row) row.classList.add('focused');
        if (!map || !M.hasCoords(r)) return;
        var idx = stopIndex(id);
        var marker = idx !== -1 ? route.markers[idx] : candidateMarkers[id];
        if (!marker) return;
        info.setContent(infoContent(r, idx));
        info.open(map, marker);
    }

    function styleMarker(marker, r) {
        var idx = tags.length ? tagIndex(r) : -1;
        var dimmed = tags.length && idx === -1;
        marker.setIcon({
            path: google.maps.SymbolPath.CIRCLE,
            scale: idx !== -1 ? 8 : 7,
            fillColor: placeColor(r),
            fillOpacity: dimmed ? 0.6 : 0.9,
            strokeColor: '#ffffff',
            strokeWeight: 2,
        });
        // Higher-priority tags sit above lower ones and untagged places where markers overlap
        marker.setZIndex(idx !== -1 ? 100 - idx : (dimmed ? 1 : undefined));
    }

    function renderMap() {
        if (!map) return;
        route.set(stopPlaces());
        restaurants.forEach(function (r) {
            var marker = candidateMarkers[r.id];
            if (!marker) return;
            styleMarker(marker, r);
            marker.setVisible(stopIndex(r.id) === -1 && matchesFilters(r));
        });
    }

    function initMap() {
        map = M.createMap(document.getElementById('planner-map'));
        // Never move the map to fit a popover; the user keeps their framing
        info = new google.maps.InfoWindow({ disableAutoPan: true });
        route = new M.RouteLayer(map, function (i) { focusPlace(stops[i].restaurant_id); });
        restaurants.forEach(function (r) {
            if (!M.hasCoords(r)) return;
            var marker = new google.maps.Marker({
                position: { lat: r.lat, lng: r.lng },
                map: map,
                title: r.name,
            });
            marker.addListener('click', function () { focusPlace(r.id); });
            candidateMarkers[r.id] = marker;
        });
        renderMap();
        // An existing plan opens on its stops; otherwise reopen where the user left the map
        var saved = settings.map;
        if (stops.length) {
            M.fitTo(map, stopPlaces());
        } else if (saved && isFinite(saved.lat) && isFinite(saved.lng) && isFinite(saved.zoom)) {
            map.setCenter({ lat: saved.lat, lng: saved.lng });
            map.setZoom(saved.zoom);
        } else {
            map.setCenter(TORONTO);
            map.setZoom(DEFAULT_ZOOM);
        }
        // Clicking empty map dismisses the popover (marker clicks don't reach this listener)
        map.addListener('click', function () {
            info.close();
            candidateList.querySelectorAll('.focused').forEach(function (el) { el.classList.remove('focused'); });
        });
        map.addListener('idle', function () {
            if (inViewToggle.checked) renderCandidates();
            saveSettings();
        });
    }

    function fitToFiltered() {
        if (!map) return;
        var visible = restaurants.filter(function (r) { return matchesFilters(r); });
        M.fitTo(map, stopPlaces().concat(visible));
    }

    // ---- remembered settings (per browser) ------------------------------
    var SETTINGS_KEY = 'visitPlanner.settings';
    var TORONTO = { lat: 43.6532, lng: -79.3832 };
    var DEFAULT_ZOOM = 13;

    function readSettings() {
        try {
            var v = JSON.parse(localStorage.getItem(SETTINGS_KEY));
            return v && typeof v === 'object' && !Array.isArray(v) ? v : {};
        } catch (e) { return {}; }
    }

    var settings = readSettings();

    function saveSettings() {
        settings.status = statusSelect.value;
        settings.city = citySelect.value;
        settings.sort = sortSelect.value;
        settings.inView = inViewToggle.checked;
        settings.tagOnly = tagOnlyToggle.checked;
        if (map && map.getCenter()) {
            settings.map = { lat: map.getCenter().lat(), lng: map.getCenter().lng(), zoom: map.getZoom() };
        }
        try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings)); } catch (e) { /* storage unavailable */ }
    }

    function restoreSelect(select, value) {
        if (typeof value !== 'string') return;
        var exists = Array.prototype.some.call(select.options, function (o) { return o.value === value; });
        if (exists) select.value = value;
    }

    (function restoreSettings() {
        restoreSelect(statusSelect, settings.status);
        restoreSelect(citySelect, settings.city);
        restoreSelect(sortSelect, settings.sort);
        inViewToggle.checked = typeof settings.inView === 'boolean' ? settings.inView : true;
        tagOnlyToggle.checked = settings.tagOnly === true;
    }());

    [statusSelect, citySelect, sortSelect, inViewToggle, tagOnlyToggle].forEach(function (el) {
        el.addEventListener('change', saveSettings);
    });

    // ---- wiring --------------------------------------------------------
    function refresh() {
        renderStops();
        renderCandidates();
        renderMap();
    }

    var searchTimer = null;
    searchInput.addEventListener('input', function () {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(function () { renderCandidates(); renderMap(); }, 150);
    });
    statusSelect.addEventListener('change', function () { renderCandidates(); renderMap(); });
    citySelect.addEventListener('change', function () { renderCandidates(); renderMap(); fitToFiltered(); });
    sortSelect.addEventListener('change', renderCandidates);
    // Plan pane collapse, remembered per browser
    var PANE_STORAGE_KEY = 'visitPlanner.planPaneCollapsed';
    var planPane = document.getElementById('plan-pane');
    var paneToggle = document.getElementById('plan-pane-toggle');

    function setPaneCollapsed(collapsed) {
        planPane.classList.toggle('collapsed', collapsed);
        paneToggle.setAttribute('aria-expanded', String(!collapsed));
        paneToggle.title = collapsed ? 'Show plan details' : 'Collapse plan details';
        try { localStorage.setItem(PANE_STORAGE_KEY, collapsed ? '1' : '0'); } catch (e) { /* storage unavailable */ }
    }

    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && !planPane.classList.contains('collapsed') && window.matchMedia('(min-width: 992px)').matches) {
            setPaneCollapsed(true);
        }
    });
    paneToggle.addEventListener('click', function () { setPaneCollapsed(!planPane.classList.contains('collapsed')); });
    document.getElementById('plan-pane-rail').addEventListener('click', function () { setPaneCollapsed(false); });
    nameInput.addEventListener('input', function () {
        document.getElementById('rail-label').textContent = nameInput.value.trim() || 'Plan details';
    });
    (function restorePane() {
        var collapsed = false;
        try { collapsed = localStorage.getItem(PANE_STORAGE_KEY) === '1'; } catch (e) { /* storage unavailable */ }
        // Saving without a name reopens the pane, so no need to force it open here
        if (collapsed) setPaneCollapsed(true);
        document.getElementById('rail-label').textContent = initial.name || 'Plan details';
    }());

    tagOnlyToggle.addEventListener('change', function () { renderCandidates(); renderMap(); });
    document.getElementById('tag-add').addEventListener('click', function () {
        var used = tags.map(function (t) { return t.color; });
        var color = TAG_PALETTE.filter(function (c) { return used.indexOf(c) === -1; })[0] || TAG_PALETTE[tags.length % TAG_PALETTE.length];
        tags.push({ color: color, condition: 'max_excitement', op: 'gte', value: CONDITIONS.max_excitement.value });
        tagsChanged(true);
    });
    inViewToggle.addEventListener('change', renderCandidates);
    [nameInput, dateInput, notesInput].forEach(function (el) { el.addEventListener('input', markDirty); });

    window.addEventListener('beforeunload', function (e) {
        if (dirty) { e.preventDefault(); e.returnValue = ''; }
    });

    saveBtn.addEventListener('click', function () {
        saveError.classList.add('d-none');
        if (!nameInput.value.trim()) {
            saveError.textContent = 'Give the plan a name.';
            saveError.classList.remove('d-none');
            setPaneCollapsed(false);
            nameInput.focus();
            return;
        }
        saveBtn.disabled = true;
        saveStatus.textContent = 'Saving…';
        fetch(SAVE_URL, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': document.querySelector('#csrf-holder [name=csrfmiddlewaretoken]').value,
            },
            body: JSON.stringify({
                name: nameInput.value.trim(),
                planned_date: dateInput.value,
                notes: notesInput.value,
                stops: stops,
            }),
        }).then(function (resp) {
            return resp.json().catch(function () { return {}; }).then(function (data) {
                if (!resp.ok) throw new Error(data.error || 'Could not save the plan (HTTP ' + resp.status + ').');
                return data;
            });
        }).then(function (data) {
            dirty = false;
            window.location.href = data.url;
        }).catch(function (err) {
            saveBtn.disabled = false;
            saveStatus.textContent = 'Unsaved changes';
            saveError.textContent = err.message;
            saveError.classList.remove('d-none');
        });
    });

    renderTagEditor();
    renderLegend();
    refresh();
    saveStatus.textContent = '';
    if (MAPS_API_KEY) {
        M.load(MAPS_API_KEY).then(initMap).catch(function () {
            document.getElementById('planner-map').innerHTML =
                '<div class="h-100 d-flex align-items-center justify-content-center text-muted">Google Maps failed to load.</div>';
        });
    }
}());
