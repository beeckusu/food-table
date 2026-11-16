/*
 * Quick review draft-builder (FT-202).
 *
 * Photos live only in browser memory until their group is saved; each group
 * is POSTed as multipart (payload JSON + photo_<key> files) and becomes a
 * draft Review that can be finished in the full review modal.
 */
(function () {
    'use strict';

    var CFG = window.QUICK_DRAFT;
    var QUICK_RATINGS = [50, 60, 70, 80, 90];

    var photos = {};        // key -> {key, file, url, takenAt (ms)}
    var groups = [];        // see newGroup()
    var selected = new Set();
    var lastClicked = null;
    var nextKey = 1;
    var nextGroupId = 1;

    // ---------- pure helpers ----------

    function escapeHtml(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    function pad(n) { return (n < 10 ? '0' : '') + n; }
    function toDateStr(ms) { var d = new Date(ms); return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
    function toTimeStr(ms) { var d = new Date(ms); return pad(d.getHours()) + ':' + pad(d.getMinutes()); }

    // Split photo keys (any order) into runs where consecutive photos are at most gapMs apart.
    function splitByTimeGap(keys, gapMs) {
        var sorted = keys.slice().sort(function (a, b) { return photos[a].takenAt - photos[b].takenAt; });
        var runs = [];
        sorted.forEach(function (k, i) {
            if (i === 0 || photos[k].takenAt - photos[sorted[i - 1]].takenAt > gapMs) runs.push([]);
            runs[runs.length - 1].push(k);
        });
        return runs;
    }

    // Read EXIF DateTimeOriginal (or DateTime) from a JPEG ArrayBuffer. Returns ms or null.
    function readExifDate(buf) {
        var view = new DataView(buf);
        if (view.byteLength < 4 || view.getUint16(0) !== 0xFFD8) return null;
        var offset = 2;
        while (offset + 4 <= view.byteLength) {
            var marker = view.getUint16(offset);
            var size = view.getUint16(offset + 2);
            if (marker === 0xFFE1 && offset + 10 <= view.byteLength && view.getUint32(offset + 4) === 0x45786966) {
                return parseTiffDate(view, offset + 10);
            }
            if ((marker & 0xFF00) !== 0xFF00 || marker === 0xFFDA) break;
            offset += 2 + size;
        }
        return null;
    }

    function parseTiffDate(view, tiff) {
        try {
            var little = view.getUint16(tiff) === 0x4949;
            var u16 = function (o) { return view.getUint16(o, little); };
            var u32 = function (o) { return view.getUint32(o, little); };
            var readAscii = function (o, len) {
                var s = '';
                for (var i = 0; i < len - 1; i++) s += String.fromCharCode(view.getUint8(o + i));
                return s;
            };
            var findTags = function (ifd) {
                var out = {};
                var count = u16(ifd);
                for (var i = 0; i < count; i++) {
                    var entry = ifd + 2 + i * 12;
                    var tag = u16(entry);
                    if (tag === 0x8769) out.exifPtr = u32(entry + 8);
                    if (tag === 0x9003 || tag === 0x0132) out[tag] = readAscii(tiff + u32(entry + 8), u32(entry + 4));
                }
                return out;
            };
            var ifd0 = findTags(tiff + u32(tiff + 4));
            var str = null;
            if (ifd0.exifPtr) str = findTags(tiff + ifd0.exifPtr)[0x9003] || null;
            str = str || ifd0[0x0132] || null;
            var m = str && str.match(/^(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2}):(\d{2})/);
            if (!m) return null;
            return new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]).getTime();
        } catch (e) {
            return null;
        }
    }

    // Filename patterns that carry the capture time. Each regex must capture
    // year, month, day, hour, minute, second in that order. Add new phone /
    // app naming schemes here.
    var FILENAME_TIME_PATTERNS = [
        // 20260430_114059.jpg, IMG_20260430_114059.jpg, PXL_20260430_114059123.jpg, Screenshot_20260430-114059.png
        /(?:^|\D)(\d{4})(\d{2})(\d{2})[_-](\d{2})(\d{2})(\d{2})/,
        // 2026-04-30 11.40.59.jpg, 2026-04-30_11-40-59.jpg, 2026-04-30T11:40:59.jpg
        /(?:^|\D)(\d{4})-(\d{2})-(\d{2})[ _T-](\d{2})[.:-](\d{2})[.:-](\d{2})/
    ];

    // Parse a capture time from a filename. Returns ms (local time) or null.
    function parseFilenameDate(name) {
        for (var i = 0; i < FILENAME_TIME_PATTERNS.length; i++) {
            var m = String(name).match(FILENAME_TIME_PATTERNS[i]);
            if (!m) continue;
            var y = +m[1], mo = +m[2], d = +m[3], h = +m[4], mi = +m[5], s = +m[6];
            if (y < 1990 || y > 2100 || mo < 1 || mo > 12 || d < 1 || d > 31 || h > 23 || mi > 59 || s > 59) continue;
            var date = new Date(y, mo - 1, d, h, mi, s);
            if (date.getMonth() !== mo - 1) continue; // e.g. Feb 31
            return date.getTime();
        }
        return null;
    }

    function getCsrf() {
        var c = document.cookie.split(';').find(function (s) { return s.trim().startsWith('csrftoken='); });
        return c ? decodeURIComponent(c.trim().slice('csrftoken='.length)) : '';
    }

    // ---------- state ----------

    function newGroup(keys) {
        var g = {
            id: nextGroupId++,
            keys: keys || [],
            restaurant: null,           // {mode:'search', id, name} | {mode:'new', name}
            rating: null,
            visitDate: '',
            entryTime: '',
            partySize: 1,
            dishes: [],                 // {id, name, rating, cost, keys:[]}
            saved: null,                // {url} once saved
            error: '',
            saving: false
        };
        prefillTimes(g);
        return g;
    }

    function prefillTimes(g) {
        if (!g.keys.length) return;
        var earliest = Math.min.apply(null, g.keys.map(function (k) { return photos[k].takenAt; }));
        g.visitDate = toDateStr(earliest);
        g.entryTime = toTimeStr(earliest);
    }

    function groupOf(key) { return groups.find(function (g) { return g.keys.indexOf(key) !== -1; }); }
    function dishOf(g, key) { return g.dishes.find(function (d) { return d.keys.indexOf(key) !== -1; }); }
    function editableGroups() { return groups.filter(function (g) { return !g.saved; }); }
    var nextDishId = 1;

    function detachFromDish(g, key) {
        g.dishes.forEach(function (d) { d.keys = d.keys.filter(function (k) { return k !== key; }); });
    }

    function removeKeyFromGroups(key) {
        groups.forEach(function (g) {
            if (g.saved) return;
            detachFromDish(g, key);
            g.keys = g.keys.filter(function (k) { return k !== key; });
        });
    }

    function dropEmptyGroups() {
        groups = groups.filter(function (g) { return g.saved || g.keys.length; });
    }

    function sortGroups() {
        groups.sort(function (a, b) {
            var ta = a.keys.length ? photos[a.keys[0]].takenAt : 0;
            var tb = b.keys.length ? photos[b.keys[0]].takenAt : 0;
            return ta - tb;
        });
    }

    // ---------- adding photos ----------

    function addFiles(fileList) {
        var msg = document.getElementById('qdUploadMsg');
        msg.textContent = '';
        var rejected = [];
        var files = Array.prototype.filter.call(fileList, function (f) {
            var ok = /^image\/(jpeg|png|webp|gif)$/.test(f.type) && f.size <= 10 * 1024 * 1024;
            if (!ok) rejected.push(f.name);
            return ok;
        });
        if (rejected.length) {
            msg.textContent = 'Skipped (not JPEG/PNG/WebP/GIF or over 10MB): ' + rejected.join(', ');
        }
        Promise.all(files.map(function (file) {
            var key = String(nextKey++);
            // Capture time priority: EXIF (below, JPEG only) > filename > file modified time.
            var p = {
                key: key, file: file, url: URL.createObjectURL(file),
                takenAt: parseFilenameDate(file.name) || file.lastModified || Date.now()
            };
            photos[key] = p;
            if (file.type !== 'image/jpeg') return Promise.resolve(key);
            return file.slice(0, 256 * 1024).arrayBuffer().then(function (buf) {
                var t = readExifDate(buf);
                if (t) p.takenAt = t;
                return key;
            }).catch(function () { return key; });
        })).then(function (keys) {
            if (!keys.length) return;
            var gapMs = gapMinutes() * 60000;
            splitByTimeGap(keys, gapMs).forEach(function (run) {
                // Join an unsaved group whose photos are within the gap, else start a new group.
                var target = editableGroups().find(function (g) {
                    return g.keys.some(function (k) {
                        return Math.abs(photos[k].takenAt - photos[run[0]].takenAt) <= gapMs ||
                            Math.abs(photos[k].takenAt - photos[run[run.length - 1]].takenAt) <= gapMs;
                    });
                });
                if (target) {
                    target.keys = target.keys.concat(run).sort(function (a, b) { return photos[a].takenAt - photos[b].takenAt; });
                } else {
                    groups.push(newGroup(run));
                }
            });
            sortGroups();
            render();
        });
    }

    function gapMinutes() {
        var v = parseInt(document.getElementById('qdGap').value, 10);
        return v > 0 ? v : 90;
    }

    function regroup() {
        var editable = editableGroups();
        var keys = [];
        editable.forEach(function (g) { keys = keys.concat(g.keys); });
        if (!keys.length) return;
        if (editable.some(function (g) { return g.dishes.length || g.restaurant || g.rating != null; }) &&
            !confirm('Regrouping clears restaurants, ratings and dishes on unsaved groups. Continue?')) return;
        groups = groups.filter(function (g) { return g.saved; });
        splitByTimeGap(keys, gapMinutes() * 60000).forEach(function (run) { groups.push(newGroup(run)); });
        sortGroups();
        selected.clear();
        render();
    }

    // ---------- selection actions ----------

    function selectedInEditable() {
        return Array.from(selected).filter(function (k) { var g = groupOf(k); return g && !g.saved; });
    }

    function makeDish() {
        var keys = selectedInEditable();
        if (!keys.length) return;
        var g = groupOf(keys[0]);
        keys = keys.filter(function (k) { return groupOf(k) === g; });
        keys.forEach(function (k) { detachFromDish(g, k); });
        g.dishes = g.dishes.filter(function (d) { return d.keys.length; });
        var dish = { id: nextDishId++, name: '', rating: null, cost: '', keys: keys };
        g.dishes.push(dish);
        selected.clear();
        render();
        var input = document.querySelector('[data-dish-id="' + dish.id + '"] [data-field="name"]');
        if (input) input.focus();
    }

    function eachRemainingIsDish(g) {
        g.keys.forEach(function (k) {
            if (!dishOf(g, k)) g.dishes.push({ id: nextDishId++, name: '', rating: null, cost: '', keys: [k] });
        });
        render();
    }

    function moveSelected(targetGroup) {
        placePhotos(selectedInEditable(), targetGroup, { area: 'group' });
    }

    // Insert key into g.keys at its capture-time position (keeps manual order of the rest).
    function insertByTime(g, key) {
        var t = photos[key].takenAt;
        var idx = g.keys.findIndex(function (k) { return photos[k].takenAt > t; });
        if (idx === -1) g.keys.push(key); else g.keys.splice(idx, 0, key);
    }

    function pruneDishes() {
        groups.forEach(function (g) { g.dishes = g.dishes.filter(function (d) { return d.keys.length || d.name; }); });
    }

    function finishMove(tg) {
        pruneDishes();
        if (groups.indexOf(tg) === -1) groups.push(tg);
        if (!tg.visitDate) prefillTimes(tg);
        dropEmptyGroups();
        sortGroups();
        selected.clear();
        render();
    }

    /*
     * Move photos to a place in group tg. target.area is:
     *   'tiles'    - the group's photo strip; keeps dish assignment within the same group,
     *                beforeKey (optional) reorders the strip
     *   'dish'     - into target.dish, before target.beforeKey (or at the end)
     *   'new-dish' - into a new dish at the end of tg's dishes
     *   'no-dish'  - in tg, not in any dish (review-level photos)
     *   'group'    - just into tg
     */
    function placePhotos(keys, tg, target) {
        keys = keys.filter(function (k) { return k !== target.beforeKey; });
        if (!keys.length) return;
        var keepDish = target.area === 'tiles' || target.area === 'group';
        // Dishes whose photos all move to another group travel with them (when dish membership is kept).
        var carried = [];
        if (keepDish) {
            groups.forEach(function (g) {
                if (g === tg || g.saved) return;
                g.dishes.forEach(function (d) {
                    if (d.keys.length && d.keys.every(function (k) { return keys.indexOf(k) !== -1; })) {
                        carried.push({ dish: d, keys: d.keys.slice() });
                    }
                });
                g.dishes = g.dishes.filter(function (d) { return !carried.some(function (c) { return c.dish === d; }); });
            });
        }
        keys.forEach(function (k) {
            var g = groupOf(k);
            if (g === tg) { if (!keepDish) detachFromDish(g, k); }
            else removeKeyFromGroups(k);
        });
        keys.forEach(function (k) { if (tg.keys.indexOf(k) === -1) insertByTime(tg, k); });
        carried.forEach(function (c) { c.dish.keys = c.keys; tg.dishes.push(c.dish); });

        if (target.area === 'tiles' && target.beforeKey !== undefined) {
            tg.keys = tg.keys.filter(function (k) { return keys.indexOf(k) === -1; });
            var at = target.beforeKey ? tg.keys.indexOf(target.beforeKey) : tg.keys.length;
            Array.prototype.splice.apply(tg.keys, [at, 0].concat(keys));
        } else if (target.area === 'dish') {
            var d = target.dish;
            var idx = target.beforeKey ? d.keys.indexOf(target.beforeKey) : -1;
            Array.prototype.splice.apply(d.keys, [idx === -1 ? d.keys.length : idx, 0].concat(keys));
        } else if (target.area === 'new-dish') {
            tg.dishes.push({ id: nextDishId++, name: '', rating: null, cost: '', keys: keys });
        }
        finishMove(tg);
    }

    // Move dish (with its photos) before beforeDish in group tg, or to the end.
    function placeDish(srcGroup, dish, tg, beforeDish) {
        if (dish === beforeDish) return;
        srcGroup.dishes = srcGroup.dishes.filter(function (d) { return d !== dish; });
        if (srcGroup !== tg) {
            srcGroup.keys = srcGroup.keys.filter(function (k) { return dish.keys.indexOf(k) === -1; });
            dish.keys.forEach(function (k) { insertByTime(tg, k); });
        }
        var idx = beforeDish ? tg.dishes.indexOf(beforeDish) : -1;
        tg.dishes.splice(idx === -1 ? tg.dishes.length : idx, 0, dish);
        finishMove(tg);
    }

    function shiftDish(g, dish, delta) {
        var i = g.dishes.indexOf(dish), j = i + delta;
        if (j < 0 || j >= g.dishes.length) return;
        g.dishes.splice(i, 1);
        g.dishes.splice(j, 0, dish);
        render();
    }

    // Toolbar "Add to dish…": value is "<groupId>:<dishId>" or "<groupId>:new".
    function addSelectedToDish(value) {
        var parts = value.split(':');
        var g = groups.find(function (x) { return String(x.id) === parts[0]; });
        if (!g) return;
        if (parts[1] === 'new') { placePhotos(selectedInEditable(), g, { area: 'new-dish' }); return; }
        var d = g.dishes.find(function (x) { return String(x.id) === parts[1]; });
        if (d) placePhotos(selectedInEditable(), g, { area: 'dish', dish: d });
    }

    function unassignSelected() {
        selectedInEditable().forEach(function (k) { detachFromDish(groupOf(k), k); });
        selected.clear();
        render();
    }

    function removeSelected() {
        var keys = selectedInEditable();
        if (!keys.length || !confirm('Remove ' + keys.length + ' photo(s)?')) return;
        keys.forEach(function (k) {
            removeKeyFromGroups(k);
            URL.revokeObjectURL(photos[k].url);
            delete photos[k];
        });
        groups.forEach(function (g) { g.dishes = g.dishes.filter(function (d) { return d.keys.length || d.name; }); });
        dropEmptyGroups();
        selected.clear();
        render();
    }

    function onTileClick(e, key) {
        var g = groupOf(key);
        if (!g || g.saved) return;
        if (e.shiftKey && lastClicked && groupOf(lastClicked) === g) {
            var a = g.keys.indexOf(lastClicked), b = g.keys.indexOf(key);
            g.keys.slice(Math.min(a, b), Math.max(a, b) + 1).forEach(function (k) { selected.add(k); });
        } else if (selected.has(key)) {
            selected.delete(key);
        } else {
            selected.add(key);
        }
        lastClicked = key;
        renderSelection();
    }

    // ---------- rendering ----------

    function tileHtml(g, key) {
        var p = photos[key];
        var dish = dishOf(g, key);
        var label = dish ? (dish.name || 'Dish ' + (g.dishes.indexOf(dish) + 1)) : '';
        return '<div class="qd-tile' + (selected.has(key) ? ' qd-selected' : '') + '" data-key="' + key + '" draggable="' + (!g.saved) + '" title="' + escapeHtml(p.file.name) + '">' +
            '<img src="' + p.url + '" alt="">' +
            '<span class="qd-time badge text-bg-dark">' + toTimeStr(p.takenAt) + '</span>' +
            (label ? '<span class="qd-badge badge text-bg-primary">' + escapeHtml(label) + '</span>' : '') +
            '</div>';
    }

    function ratingButtons(current, scope) {
        return QUICK_RATINGS.map(function (r) {
            return '<button type="button" class="btn btn-sm ' + (current === r ? 'btn-primary' : 'btn-outline-primary') +
                '" data-rate="' + r + '" data-scope="' + scope + '">' + r + '</button>';
        }).join('');
    }

    function isEditingNew(g) { return !g.saved && g.restaurant && g.restaurant.mode === 'new'; }

    var nextRestaurantUid = 1;

    function newRestaurant(name) {
        return {
            mode: 'new', name: name || '', isPopUp: false, website: '',
            address: '', city: '', province: '', country: '', postalCode: '',
            googlePlaceId: '', placesSessionUsed: false, _uid: nextRestaurantUid++
        };
    }

    // Inline "create new restaurant" form; same fields as the review modal's.
    function newRestaurantHtml(r) {
        var input = function (prop, label, cls, extra) {
            return '<div class="' + cls + '"><label class="form-label small mb-1">' + label + '</label>' +
                '<input type="text" class="form-control form-control-sm" data-field="new-' + prop + '" value="' + escapeHtml(r[prop]) + '"' + (extra || '') + '></div>';
        };
        return '<div class="border rounded p-2 bg-body-tertiary">' +
            '<div class="d-flex align-items-center mb-2"><span class="badge text-bg-warning me-2">New restaurant</span>' +
                '<button type="button" class="btn btn-sm btn-link p-0 ms-auto" data-action="cancel-new-restaurant">back to search</button></div>' +
            (CFG.mapsKey && !r.isPopUp
                ? '<div class="mb-2"><input type="text" class="form-control form-control-sm" data-field="places-search" placeholder="Look up on Google to fill in the address" autocomplete="off"></div>'
                : '') +
            '<div class="row g-2">' +
                input('name', 'Name *', 'col-12 col-md-6') +
                '<div class="col-12 col-md-6 d-flex align-items-end"><div class="form-check mb-1">' +
                    '<input class="form-check-input" type="checkbox" id="qdPopUp' + r._uid + '" data-field="new-isPopUp"' + (r.isPopUp ? ' checked' : '') + '>' +
                    '<label class="form-check-label small" for="qdPopUp' + r._uid + '">Pop-up (no fixed address)</label></div></div>' +
                (r.isPopUp
                    ? input('website', 'Website *', 'col-12', ' placeholder="https://"')
                    : input('address', 'Street address', 'col-12 col-md-6') +
                      input('city', 'City', 'col-6 col-md-3') +
                      input('province', 'Province / state', 'col-6 col-md-3') +
                      input('country', 'Country', 'col-6 col-md-3') +
                      input('postalCode', 'Postal code', 'col-6 col-md-3')) +
            '</div></div>';
    }

    function restaurantHtml(g) {
        var r = g.restaurant;
        if (isEditingNew(g)) return newRestaurantHtml(r);
        if (r) {
            return '<div class="d-flex align-items-center gap-2">' +
                '<span class="fw-semibold">' + escapeHtml(r.name) + '</span>' +
                (r.mode === 'new' ? '<span class="badge text-bg-warning">new</span>' : '') +
                (r.address ? '<span class="small text-muted">' + escapeHtml(r.address) + '</span>' : '') +
                (g.saved ? '' : '<button type="button" class="btn btn-sm btn-link p-0" data-action="change-restaurant">change</button>') +
                '</div>';
        }
        return '<div class="position-relative">' +
            '<input type="text" class="form-control form-control-sm" data-field="restaurant-search" placeholder="Search restaurants…" autocomplete="off">' +
            '<div class="qd-results list-group shadow-sm"></div>' +
            '</div>';
    }

    function thumbHtml(g, k) {
        return '<span class="qd-thumb' + (selected.has(k) ? ' qd-selected' : '') + '" data-key="' + k + '" draggable="' + (!g.saved) + '" title="' + escapeHtml(photos[k].file.name) + '">' +
            '<img src="' + photos[k].url + '" alt=""></span>';
    }

    function dishRowHtml(g, d, i) {
        var dis = g.saved ? ' disabled' : '';
        var handle = g.saved ? '' :
            '<div class="col-auto d-flex align-items-center gap-1">' +
                '<span class="qd-dish-handle text-muted" draggable="true" title="Drag to reorder or move to another group"><i class="bi bi-grip-vertical"></i></span>' +
                '<div class="btn-group-vertical btn-group-sm">' +
                    '<button type="button" class="btn btn-outline-secondary py-0 px-1" data-action="dish-up" title="Move up"' + (i === 0 ? ' disabled' : '') + '><i class="bi bi-chevron-up"></i></button>' +
                    '<button type="button" class="btn btn-outline-secondary py-0 px-1" data-action="dish-down" title="Move down"' + (i === g.dishes.length - 1 ? ' disabled' : '') + '><i class="bi bi-chevron-down"></i></button>' +
                '</div>' +
            '</div>';
        return '<div class="row g-2 align-items-center mb-2 qd-dish-row" data-dish-id="' + d.id + '">' +
            handle +
            '<div class="col-auto qd-dish-thumbs">' +
                (d.keys.length ? d.keys.map(function (k) { return thumbHtml(g, k); }).join('') : '<span class="small text-muted">drop photos here</span>') +
            '</div>' +
            '<div class="col-12 col-md"><input type="text" class="form-control form-control-sm" data-field="name" placeholder="Dish ' + (i + 1) + ' name" value="' + escapeHtml(d.name) + '"' + dis + '></div>' +
            '<div class="col-auto d-flex gap-1 align-items-center">' +
                '<div class="btn-group">' + (g.saved ? '' : ratingButtons(d.rating, 'dish')) + '</div>' +
                '<input type="number" class="form-control form-control-sm" style="width:70px" min="0" max="100" data-field="rating" placeholder="0-100" value="' + (d.rating == null ? '' : d.rating) + '"' + dis + '>' +
            '</div>' +
            '<div class="col-auto"><div class="input-group input-group-sm" style="width:110px"><span class="input-group-text">$</span>' +
                '<input type="number" class="form-control" min="0" step="0.01" data-field="cost" placeholder="price" value="' + escapeHtml(d.cost) + '"' + dis + '></div></div>' +
            (g.saved ? '' : '<div class="col-auto"><button type="button" class="btn btn-sm btn-outline-danger" data-action="delete-dish" title="Remove dish (photos stay in the group)"><i class="bi bi-x"></i></button></div>') +
            '</div>';
    }

    function groupHtml(g, idx) {
        var dis = g.saved ? ' disabled' : '';
        var unassigned = g.keys.filter(function (k) { return !dishOf(g, k); }).length;
        var status = g.saved
            ? '<span class="text-success"><i class="bi bi-check-circle"></i> Saved as draft — <a href="' + g.saved.url + '">open review</a></span>'
            : (g.saving ? '<span class="text-muted">Saving…</span>' : (g.error ? '<span class="text-danger">' + escapeHtml(g.error) + '</span>' : ''));
        return '<div class="card shadow-sm mb-3 qd-group' + (g.saved ? ' qd-saved' : '') + '" data-group-id="' + g.id + '">' +
            '<div class="card-header d-flex flex-wrap align-items-center gap-2">' +
                '<strong>Group ' + (idx + 1) + '</strong>' +
                '<span class="small text-muted">' + g.keys.length + ' photo(s), ' + g.dishes.length + ' dish(es)</span>' +
                '<span class="ms-auto small">' + status + '</span>' +
            '</div>' +
            '<div class="card-body">' +
                '<div class="qd-tiles mb-3" data-drop-group="' + g.id + '">' + g.keys.map(function (k) { return tileHtml(g, k); }).join('') + '</div>' +
                '<div class="row g-2 mb-3">' +
                    '<div class="' + (isEditingNew(g) ? 'col-12' : 'col-12 col-lg-5') + '"><label class="form-label small mb-1">Restaurant</label>' + restaurantHtml(g) + '</div>' +
                    '<div class="col-6 col-lg-2"><label class="form-label small mb-1">Visit date</label><input type="date" class="form-control form-control-sm" data-field="visitDate" value="' + g.visitDate + '"' + dis + '></div>' +
                    '<div class="col-3 col-lg-2"><label class="form-label small mb-1">Time</label><input type="time" class="form-control form-control-sm" data-field="entryTime" value="' + g.entryTime + '"' + dis + '></div>' +
                    '<div class="col-3 col-lg-1"><label class="form-label small mb-1">Party</label><input type="number" min="1" class="form-control form-control-sm" data-field="partySize" value="' + g.partySize + '"' + dis + '></div>' +
                '</div>' +
                '<div class="d-flex flex-wrap align-items-center gap-2 mb-3">' +
                    '<label class="form-label small mb-0 me-1">Overall rating</label>' +
                    '<div class="btn-group">' + (g.saved ? '' : ratingButtons(g.rating, 'group')) + '</div>' +
                    '<input type="number" class="form-control form-control-sm" style="width:80px" min="0" max="100" data-field="rating" placeholder="0-100" value="' + (g.rating == null ? '' : g.rating) + '"' + dis + '>' +
                '</div>' +
                '<div class="d-flex align-items-center gap-2 mb-2"><h6 class="mb-0">Dishes</h6>' +
                    (g.saved || !unassigned ? '' : '<button type="button" class="btn btn-sm btn-outline-secondary" data-action="each-dish">Each unassigned photo is a dish (' + unassigned + ')</button>') +
                '</div>' +
                (g.dishes.length ? g.dishes.map(function (d, i) { return dishRowHtml(g, d, i); }).join('')
                    : '<p class="small text-muted mb-2">No dishes yet. Select photos and press <kbd>D</kbd>, or drag them below. Photos not in a dish are saved on the review itself.</p>') +
                (g.saved ? '' :
                    '<div class="d-flex gap-2 mt-2">' +
                        '<div class="qd-zone flex-fill" data-zone="new-dish"><i class="bi bi-plus-circle"></i> Drop here for a new dish</div>' +
                        '<div class="qd-zone flex-fill" data-zone="no-dish"><i class="bi bi-dash-circle"></i> Drop here to take out of its dish</div>' +
                    '</div>') +
            '</div></div>';
    }

    function render() {
        var container = document.getElementById('qdGroups');
        container.innerHTML = groups.map(groupHtml).join('');
        document.getElementById('qdToolbar').classList.toggle('d-none', !groups.length);
        document.getElementById('qdToolbar').classList.toggle('d-flex', !!groups.length);
        renderSelection();
    }

    function renderSelection() {
        document.querySelectorAll('.qd-tile, .qd-thumb').forEach(function (t) {
            t.classList.toggle('qd-selected', selected.has(t.dataset.key));
        });
        document.getElementById('qdSelCount').textContent = selected.size + ' selected';
        var groupLabel = function (g, i) { return 'Group ' + (i + 1) + (g.restaurant ? ' — ' + escapeHtml(g.restaurant.name) : ''); };
        var sel = document.querySelector('#qdToolbar [data-action="move-to"]');
        sel.innerHTML = '<option value="">Move to group…</option>' + groups.map(function (g, i) {
            return g.saved ? '' : '<option value="' + g.id + '">' + groupLabel(g, i) + '</option>';
        }).join('');
        // Dishes of the groups the selection is in.
        var selGroups = new Set(selectedInEditable().map(groupOf));
        var dishSel = document.querySelector('#qdToolbar [data-action="add-to-dish"]');
        dishSel.innerHTML = '<option value="">Add to dish…</option>' + groups.map(function (g, i) {
            if (!selGroups.has(g)) return '';
            return '<optgroup label="' + groupLabel(g, i) + '">' +
                g.dishes.map(function (d, j) {
                    return '<option value="' + g.id + ':' + d.id + '">' + escapeHtml(d.name || 'Dish ' + (j + 1)) + '</option>';
                }).join('') +
                '<option value="' + g.id + ':new">+ New dish</option></optgroup>';
        }).join('');
        dishSel.disabled = !selGroups.size;
    }

    // ---------- restaurant search ----------

    var searchTimer = null;
    function onRestaurantSearch(input, g) {
        var results = input.parentNode.querySelector('.qd-results');
        var q = input.value.trim();
        clearTimeout(searchTimer);
        if (q.length < 2) { results.innerHTML = ''; return; }
        searchTimer = setTimeout(function () {
            fetch(CFG.searchUrl + '?q=' + encodeURIComponent(q), { credentials: 'same-origin' })
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (input.value.trim() !== q) return;
                    var items = (data.results || []).map(function (r) {
                        var addr = [r.street_address, r.city].filter(Boolean).join(', ');
                        return '<button type="button" class="list-group-item list-group-item-action py-1" data-pick-id="' + r.id + '" data-pick-name="' + escapeHtml(r.name) + '" data-pick-addr="' + escapeHtml(addr) + '">' +
                            escapeHtml(r.name) + (addr ? ' <small class="text-muted">' + escapeHtml(addr) + '</small>' : '') + '</button>';
                    });
                    items.push('<button type="button" class="list-group-item list-group-item-action py-1 text-primary" data-pick-new="' + escapeHtml(q) + '">' +
                        '<i class="bi bi-plus-circle"></i> Add new restaurant “' + escapeHtml(q) + '”</button>');
                    results.innerHTML = items.join('');
                    g._pendingSearch = q;
                });
        }, 250);
    }

    // ---------- saving ----------

    function validateGroup(g) {
        if (!g.restaurant) return 'Pick a restaurant';
        if (g.restaurant.mode === 'new') {
            if (!g.restaurant.name.trim()) return 'New restaurant needs a name';
            if (g.restaurant.isPopUp && !g.restaurant.website.trim()) return 'Pop-up restaurants need a website';
        }
        if (g.rating == null || isNaN(g.rating) || g.rating < 0 || g.rating > 100) return 'Give an overall rating (0-100)';
        if (!g.visitDate) return 'Visit date is required';
        for (var i = 0; i < g.dishes.length; i++) {
            if (!g.dishes[i].name.trim()) return 'Dish ' + (i + 1) + ' needs a name';
            var r = g.dishes[i].rating;
            if (r != null && (isNaN(r) || r < 0 || r > 100)) return 'Dish ' + (i + 1) + ' rating must be 0-100';
        }
        return '';
    }

    function serverError(data) {
        if (data.error) return data.error;
        if (data.errors) return Object.keys(data.errors).map(function (k) { return data.errors[k]; }).join('; ');
        return 'Save failed';
    }

    function restaurantPayload(r) {
        var out = { mode: 'new', name: r.name.trim(), isPopUp: r.isPopUp, website: r.website.trim(),
            googlePlaceId: r.googlePlaceId, placesSessionUsed: r.placesSessionUsed };
        if (!r.isPopUp) {
            ['address', 'city', 'province', 'country', 'postalCode'].forEach(function (k) { out[k] = r[k].trim(); });
        }
        return out;
    }

    function saveGroup(g) {
        var fd = new FormData();
        var inDish = new Set();
        g.dishes.forEach(function (d) { d.keys.forEach(function (k) { inDish.add(k); }); });
        var payload = {
            restaurant: g.restaurant.mode === 'new' ? restaurantPayload(g.restaurant) : { mode: 'search', id: g.restaurant.id },
            visitDate: g.visitDate,
            entryTime: g.entryTime,
            partySize: g.partySize || 1,
            rating: { overall: g.rating },
            review_photo_keys: g.keys.filter(function (k) { return !inDish.has(k); }),
            dishes: g.dishes.map(function (d) {
                return { name: d.name.trim(), rating: d.rating, cost: d.cost === '' ? null : d.cost, photo_keys: d.keys };
            })
        };
        fd.append('payload', JSON.stringify(payload));
        g.keys.forEach(function (k) { fd.append('photo_' + k, photos[k].file, photos[k].file.name); });
        g.saving = true; g.error = '';
        render();
        return fetch(CFG.createUrl, {
            method: 'POST', body: fd, credentials: 'same-origin', headers: { 'X-CSRFToken': getCsrf() }
        }).then(function (resp) {
            return resp.json().catch(function () { return { error: 'Server error (' + resp.status + ')' }; });
        }).then(function (data) {
            g.saving = false;
            if (data.success) {
                g.saved = { url: data.review_url };
                g.keys.forEach(function (k) { selected.delete(k); });
            } else {
                g.error = serverError(data);
            }
        }).catch(function (e) {
            g.saving = false;
            g.error = 'Network error: ' + e.message;
        }).then(render);
    }

    function saveAll() {
        var btn = document.getElementById('qdSaveAll');
        var msg = document.getElementById('qdSaveMsg');
        var pending = editableGroups();
        var invalid = 0;
        pending.forEach(function (g) { g.error = validateGroup(g); if (g.error) invalid++; });
        var ready = pending.filter(function (g) { return !g.error; });
        render();
        if (!ready.length) {
            msg.className = 'small text-danger';
            msg.textContent = invalid ? 'Fix the highlighted groups first.' : 'Nothing to save.';
            return;
        }
        btn.disabled = true;
        msg.className = 'small text-muted';
        msg.textContent = 'Saving ' + ready.length + ' group(s)…';
        ready.reduce(function (p, g) { return p.then(function () { return saveGroup(g); }); }, Promise.resolve())
            .then(function () {
                btn.disabled = false;
                var failed = editableGroups().length;
                msg.className = 'small ' + (failed ? 'text-danger' : 'text-success');
                msg.textContent = failed ? failed + ' group(s) still unsaved.' : 'All groups saved as drafts.';
            });
    }

    // ---------- events ----------

    function findGroup(el) {
        var card = el.closest('[data-group-id]');
        return card ? groups.find(function (g) { return String(g.id) === card.dataset.groupId; }) : null;
    }

    function findDish(g, el) {
        var row = el.closest('[data-dish-id]');
        return row ? g.dishes.find(function (d) { return String(d.id) === row.dataset.dishId; }) : null;
    }

    function parseRating(v) { return v === '' ? null : parseInt(v, 10); }

    function bind() {
        var drop = document.getElementById('qdDrop');
        var input = document.getElementById('qdFileInput');
        drop.addEventListener('click', function () { input.click(); });
        input.addEventListener('change', function () { addFiles(input.files); input.value = ''; });
        ['dragenter', 'dragover'].forEach(function (ev) {
            drop.addEventListener(ev, function (e) { if (e.dataTransfer.types.indexOf('Files') !== -1) { e.preventDefault(); drop.classList.add('qd-over'); } });
        });
        drop.addEventListener('dragleave', function () { drop.classList.remove('qd-over'); });
        drop.addEventListener('drop', function (e) { e.preventDefault(); drop.classList.remove('qd-over'); addFiles(e.dataTransfer.files); });

        document.getElementById('qdRegroup').addEventListener('click', regroup);
        document.getElementById('qdSaveAll').addEventListener('click', saveAll);

        var toolbar = document.getElementById('qdToolbar');
        toolbar.addEventListener('click', function (e) {
            var btn = e.target.closest('[data-action]');
            if (!btn || btn.tagName === 'SELECT') return;
            var a = btn.dataset.action;
            if (a === 'make-dish') makeDish();
            else if (a === 'unassign') unassignSelected();
            else if (a === 'new-group') { if (selectedInEditable().length) moveSelected(newGroup([])); }
            else if (a === 'remove') removeSelected();
            else if (a === 'clear') { selected.clear(); renderSelection(); }
        });
        toolbar.querySelector('[data-action="move-to"]').addEventListener('change', function (e) {
            var g = groups.find(function (x) { return String(x.id) === e.target.value; });
            if (g) moveSelected(g);
            e.target.value = '';
        });
        toolbar.querySelector('[data-action="add-to-dish"]').addEventListener('change', function (e) {
            if (e.target.value) addSelectedToDish(e.target.value);
            e.target.value = '';
        });

        var container = document.getElementById('qdGroups');
        container.addEventListener('click', function (e) {
            var tile = e.target.closest('.qd-tile, .qd-thumb');
            if (tile) { onTileClick(e, tile.dataset.key); return; }
            var g = findGroup(e.target);
            if (!g || g.saved) return;

            var rate = e.target.closest('[data-rate]');
            if (rate) {
                var val = parseInt(rate.dataset.rate, 10);
                if (rate.dataset.scope === 'dish') findDish(g, rate).rating = val; else g.rating = val;
                render();
                return;
            }
            var pick = e.target.closest('[data-pick-id], [data-pick-new]');
            if (pick) {
                g.restaurant = pick.dataset.pickNew != null
                    ? newRestaurant(pick.dataset.pickNew)
                    : { mode: 'search', id: parseInt(pick.dataset.pickId, 10), name: pick.dataset.pickName, address: pick.dataset.pickAddr };
                g.error = '';
                render();
                return;
            }
            var act = e.target.closest('[data-action]');
            if (!act) return;
            if (act.dataset.action === 'cancel-new-restaurant') {
                g.restaurant = null;
                render();
                return;
            }
            if (act.dataset.action === 'change-restaurant') {
                g.restaurant = null;
                render();
                var s = document.querySelector('[data-group-id="' + g.id + '"] [data-field="restaurant-search"]');
                if (s) s.focus();
            } else if (act.dataset.action === 'delete-dish') {
                var d = findDish(g, act);
                g.dishes = g.dishes.filter(function (x) { return x !== d; });
                render();
            } else if (act.dataset.action === 'dish-up' || act.dataset.action === 'dish-down') {
                shiftDish(g, findDish(g, act), act.dataset.action === 'dish-up' ? -1 : 1);
            } else if (act.dataset.action === 'each-dish') {
                eachRemainingIsDish(g);
            }
        });

        // Typing updates state in place (no re-render) so focus is kept.
        container.addEventListener('input', function (e) {
            var field = e.target.dataset.field;
            var g = findGroup(e.target);
            if (!field || !g || g.saved) return;
            if (field === 'restaurant-search') { onRestaurantSearch(e.target, g); return; }
            if (field === 'places-search') return;
            if (field.indexOf('new-') === 0) {
                var prop = field.slice(4);
                if (prop === 'isPopUp') { g.restaurant.isPopUp = e.target.checked; render(); return; }
                g.restaurant[prop] = e.target.value;
                // Editing the address by hand after a Google pick unlinks the place.
                if (prop !== 'name' && prop !== 'website') g.restaurant.googlePlaceId = '';
                return;
            }
            var d = findDish(g, e.target);
            if (d) {
                if (field === 'name') d.name = e.target.value;
                if (field === 'rating') d.rating = parseRating(e.target.value);
                if (field === 'cost') d.cost = e.target.value;
            } else if (field === 'rating') {
                g.rating = parseRating(e.target.value);
            } else if (field === 'partySize') {
                g.partySize = parseInt(e.target.value, 10) || 1;
            } else {
                g[field] = e.target.value;
            }
        });

        // Refresh tile badges / quick-rating highlights in place (a full re-render
        // here would swallow the click that caused the blur).
        container.addEventListener('input', function (e) {
            var f = e.target.dataset.field;
            var g = findGroup(e.target);
            if (!g) return;
            if (f === 'rating') {
                var scope = e.target.closest('[data-dish-id]') || e.target.parentNode;
                var val = parseRating(e.target.value);
                scope.querySelectorAll('[data-rate]').forEach(function (b) {
                    var on = parseInt(b.dataset.rate, 10) === val;
                    b.classList.toggle('btn-primary', on);
                    b.classList.toggle('btn-outline-primary', !on);
                });
            } else if (f === 'name') {
                var d = findDish(g, e.target);
                var card = e.target.closest('[data-group-id]');
                d.keys.forEach(function (k) {
                    var badge = card.querySelector('.qd-tile[data-key="' + k + '"] .qd-badge');
                    if (badge) badge.textContent = d.name || 'Dish ' + (g.dishes.indexOf(d) + 1);
                });
            }
        });

        // Places autocomplete attaches on focus, since inputs are re-created on every render.
        container.addEventListener('focusin', function (e) {
            if (e.target.dataset.field !== 'places-search') return;
            var g = findGroup(e.target);
            FoodTablePlaces.attach(e.target, CFG.mapsKey, function (place) {
                var r = g.restaurant;
                if (!r || r.mode !== 'new') return;
                if (place.name) r.name = place.name;
                r.address = place.address; r.city = place.city; r.province = place.province;
                r.country = place.country; r.postalCode = place.postalCode;
                r.googlePlaceId = place.placeId;
                r.placesSessionUsed = true;
                render();
            });
        });

        container.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' && e.target.dataset.field === 'restaurant-search') {
                e.preventDefault();
                var first = e.target.parentNode.querySelector('.qd-results [data-pick-id], .qd-results [data-pick-new]');
                if (first) first.click();
            }
        });

        // ----- drag and drop -----
        // dragState: {type:'photos', keys} or {type:'dish', group, dish}.
        // dataTransfer contents can't be read during dragover, so state lives here.
        var dragState = null;
        var marked = null;

        function clearMark() {
            if (marked) marked.classList.remove('qd-drop-before', 'qd-drop-after', 'qd-drop-into');
            marked = null;
        }
        function mark(el, cls) {
            if (marked === el && el.classList.contains(cls)) return;
            clearMark();
            el.classList.add(cls);
            marked = el;
        }
        function afterHalf(e, el, vertical) {
            var r = el.getBoundingClientRect();
            return vertical ? e.clientY > r.top + r.height / 2 : e.clientX > r.left + r.width / 2;
        }
        // Key that the drop should go before, given the hovered photo element.
        function beforeKeyFor(e, el, list) {
            if (!afterHalf(e, el, false)) return el.dataset.key;
            var next = list[list.indexOf(el.dataset.key) + 1];
            return next || null;
        }

        // Work out where a drop at this point would land. Returns {group, apply(), el, cls} or null.
        function dropTarget(e) {
            var g = findGroup(e.target);
            if (!g || g.saved || !dragState) return null;
            var zone = e.target.closest('[data-zone]');
            var thumb = e.target.closest('.qd-thumb');
            var tile = e.target.closest('.qd-tile');
            var row = e.target.closest('.qd-dish-row');
            var strip = e.target.closest('.qd-tiles');
            var card = e.target.closest('[data-group-id]');

            if (dragState.type === 'dish') {
                var ds = dragState;
                if (row) {
                    var over = findDish(g, row);
                    var after = afterHalf(e, row, true);
                    var before = after ? g.dishes[g.dishes.indexOf(over) + 1] || null : over;
                    return { el: row, cls: after ? 'qd-drop-after' : 'qd-drop-before',
                        apply: function () { placeDish(ds.group, ds.dish, g, before); } };
                }
                return { el: zone || card, cls: 'qd-drop-into', apply: function () { placeDish(ds.group, ds.dish, g, null); } };
            }

            var keys = dragState.keys;
            if (zone) {
                return { el: zone, cls: 'qd-drop-into', apply: function () { placePhotos(keys, g, { area: zone.dataset.zone }); } };
            }
            if (thumb && row) {
                var d = findDish(g, row);
                var bk = beforeKeyFor(e, thumb, d.keys);
                return { el: thumb, cls: bk === thumb.dataset.key ? 'qd-drop-before' : 'qd-drop-after',
                    apply: function () { placePhotos(keys, g, { area: 'dish', dish: d, beforeKey: bk }); } };
            }
            if (row) {
                var d2 = findDish(g, row);
                return { el: row, cls: 'qd-drop-into', apply: function () { placePhotos(keys, g, { area: 'dish', dish: d2 }); } };
            }
            if (tile) {
                var bk2 = beforeKeyFor(e, tile, g.keys);
                return { el: tile, cls: bk2 === tile.dataset.key ? 'qd-drop-before' : 'qd-drop-after',
                    apply: function () { placePhotos(keys, g, { area: 'tiles', beforeKey: bk2 }); } };
            }
            if (strip) {
                return { el: strip, cls: 'qd-drop-into', apply: function () { placePhotos(keys, g, { area: 'tiles', beforeKey: null }); } };
            }
            return { el: card, cls: 'qd-drop-into', apply: function () { placePhotos(keys, g, { area: 'group' }); } };
        }

        container.addEventListener('dragstart', function (e) {
            var handle = e.target.closest('.qd-dish-handle');
            var photo = e.target.closest('.qd-tile, .qd-thumb');
            var g = findGroup(e.target);
            if (!g || g.saved) return;
            if (handle) {
                var row = handle.closest('.qd-dish-row');
                dragState = { type: 'dish', group: g, dish: findDish(g, row) };
                e.dataTransfer.setDragImage(row, 20, 20);
            } else if (photo) {
                var key = photo.dataset.key;
                // Drag the whole selection if this photo is in it, otherwise just this photo.
                var keys = selected.has(key) ? selectedInEditable() : [key];
                dragState = { type: 'photos', keys: keys };
            } else {
                return;
            }
            e.dataTransfer.setData('text/plain', 'qd-' + dragState.type);
            e.dataTransfer.effectAllowed = 'move';
            container.classList.add('qd-dragging');
        });
        container.addEventListener('dragover', function (e) {
            var t = dropTarget(e);
            if (!t) { clearMark(); return; }
            e.preventDefault();
            e.dataTransfer.dropEffect = 'move';
            mark(t.el, t.cls);
        });
        container.addEventListener('drop', function (e) {
            var t = dropTarget(e);
            clearMark();
            if (!t) return;
            e.preventDefault();
            dragState = null;
            container.classList.remove('qd-dragging');
            t.apply();
        });
        container.addEventListener('dragend', function () {
            dragState = null;
            clearMark();
            container.classList.remove('qd-dragging');
        });

        document.addEventListener('keydown', function (e) {
            var tag = (e.target.tagName || '').toLowerCase();
            if (tag === 'input' || tag === 'textarea' || tag === 'select' || e.ctrlKey || e.metaKey || e.altKey) return;
            if (e.key === 'd' || e.key === 'D') { e.preventDefault(); makeDish(); }
            if (e.key === 'Escape') { selected.clear(); renderSelection(); }
        });

        window.addEventListener('beforeunload', function (e) {
            if (editableGroups().length) { e.preventDefault(); e.returnValue = ''; }
        });
    }

    document.addEventListener('DOMContentLoaded', bind);
})();
