// Bulk wishlist intake page (templates/wishlist/bulk_add.html). Reads window.WISHLIST_CONFIG.
(function () {
  var RESTAURANT_SEARCH_URL = window.WISHLIST_CONFIG.restaurantSearchUrl;

  // Flame picker markup (components/excitement_flames.html), rendered once server-side
  function excitementPickerHtml() {
    return document.getElementById('wbExcitementTemplate').innerHTML;
  }
  var BULK_API_URL = window.WISHLIST_CONFIG.bulkApiUrl;
  var INSTAGRAM_PREVIEW_URL = window.WISHLIST_CONFIG.instagramPreviewUrl;
  var RESTAURANT_DISHES_URL_TMPL = window.WISHLIST_CONFIG.restaurantDishesUrlTemplate;
  var DISH_TOGGLE_URL_TMPL = window.WISHLIST_CONFIG.dishToggleUrlTemplate;
  var MAPS_API_KEY = window.WISHLIST_CONFIG.mapsApiKey;

  function restaurantDishesUrl(restaurantId) {
    return RESTAURANT_DISHES_URL_TMPL.replace('/0/', '/' + restaurantId + '/');
  }

  function dishToggleUrl(dishId) {
    return DISH_TOGGLE_URL_TMPL.replace('/0/', '/' + dishId + '/');
  }

  var urls = [];
  var currentIdx = 0;
  var addedCount = 0;
  var skippedCount = 0;

  var mapsScriptLoaded = false;
  var pendingPlaceInits = [];

  function showStep(n) {
    document.querySelectorAll('[data-step]').forEach(function (el) {
      el.style.display = (el.dataset.step == n) ? '' : 'none';
    });
    document.getElementById('wbFooter0').style.display = (n === 0) ? '' : 'none';
    document.getElementById('wbFooter1').style.display = (n === 1) ? '' : 'none';
    document.getElementById('wbFooter2').style.display = (n === 2) ? '' : 'none';
  }

  // ── Step 0 → Continue ──────────────────────────────────────────────────────
  var INSTAGRAM_RE = /https?:\/\/(?:www\.)?instagram\.com\/(?:reel|p)\/[A-Za-z0-9_-]+/i;

  document.getElementById('wbStartBtn').addEventListener('click', function () {
    var text = document.getElementById('wbUrlInput').value;
    urls = text.split('\n').map(function (u) { return u.trim(); }).filter(function (u) { return INSTAGRAM_RE.test(u); });
    if (!urls.length) {
      document.getElementById('wbUrlError').textContent = 'No Instagram URLs found. Paste links to instagram.com/reel/ or instagram.com/p/ posts.';
      document.getElementById('wbUrlError').style.display = '';
      return;
    }
    document.getElementById('wbUrlError').style.display = 'none';
    currentIdx = 0;
    loadUrl(0);
    showStep(1);
  });

  function loadUrl(idx) {
    var url = urls[idx];
    var total = urls.length;
    document.getElementById('wbProgress').style.width = Math.round((idx / total) * 100) + '%';
    document.getElementById('wbProgressText').textContent = 'URL ' + (idx + 1) + ' of ' + total;
    renderEmbed(url);
    clearForm();
  }

  function renderEmbed(url) {
    var area = document.getElementById('wbEmbedArea');
    area.innerHTML = '';

    var link = document.createElement('a');
    link.href = url;
    link.target = '_blank';
    link.rel = 'noopener';
    link.className = 'btn btn-outline-secondary btn-sm w-100';
    link.innerHTML = '<i class="bi bi-instagram"></i> Open on Instagram';
    area.appendChild(link);

    var urlText = document.createElement('p');
    urlText.className = 'text-muted small text-break mb-0';
    urlText.textContent = url;
    area.appendChild(urlText);

    var description = document.createElement('p');
    description.id = 'wbDescription';
    description.className = 'small mb-0';
    description.textContent = 'Loading description…';
    area.appendChild(description);
    loadDescription(url, description);

    var bq = document.createElement('blockquote');
    bq.className = 'instagram-media';
    bq.setAttribute('data-instgrm-permalink', url);
    bq.setAttribute('data-instgrm-version', '14');
    bq.style.cssText = 'width:100%;max-width:100%;min-width:0;margin:0;';
    area.appendChild(bq);

    if (window.instgrm) window.instgrm.Embeds.process();
  }

  function loadDescription(url, el) {
    fetch(INSTAGRAM_PREVIEW_URL + '?url=' + encodeURIComponent(url))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (!document.body.contains(el)) return;
        if (data.success) {
          el.textContent = data.description;
          el.classList.remove('text-muted');
        } else {
          el.textContent = "Couldn't load description — open the link to view it.";
          el.classList.add('text-muted');
        }
      })
      .catch(function () {
        if (!document.body.contains(el)) return;
        el.textContent = "Couldn't load description — open the link to view it.";
        el.classList.add('text-muted');
      });
  }

  // ── Restaurant block template ──────────────────────────────────────────────
  function blockTemplate() {
    var hasMaps = !!MAPS_API_KEY;
    var placesHtml = hasMaps
      ? '<div class="mb-2">' +
        '<input type="text" class="form-control form-control-sm wb-places-search" placeholder="Search Google Places…" autocomplete="off">' +
        '<div class="form-text">Select a result to fill fields below.</div>' +
        '</div>'
      : '';

    return '<div class="wb-restaurant-block">' +

      '<div class="d-flex justify-content-end mb-1">' +
      '<button type="button" class="btn btn-link btn-sm text-danger p-0 wb-remove-block-btn" style="display:none;">' +
      '<i class="bi bi-x-circle"></i> Remove restaurant</button>' +
      '</div>' +

      '<div class="wb-restaurant-search">' +
      '<label class="form-label fw-semibold">Restaurant</label>' +
      '<div class="position-relative">' +
      '<input type="text" class="form-control wb-restaurant-input" placeholder="Type to search or add new…" autocomplete="off">' +
      '<input type="hidden" class="wb-restaurant-id">' +
      '<div class="wb-restaurant-suggestions dropdown-menu w-100" style="display:none;position:absolute;top:100%;z-index:1050;max-height:240px;overflow-y:auto;"></div>' +
      '</div>' +
      '<button type="button" class="btn btn-link btn-sm ps-0 mt-1 wb-new-restaurant-btn">' +
      '<i class="bi bi-plus-circle"></i> New restaurant</button>' +
      '<div class="wb-existing-dishes mt-2" style="display:none;"></div>' +
      '</div>' +

      '<div class="wb-new-restaurant-form" style="display:none;">' +
      '<div class="d-flex justify-content-between align-items-center mb-2">' +
      '<label class="form-label fw-semibold mb-0">New Restaurant</label>' +
      '<button type="button" class="btn btn-link btn-sm p-0 wb-back-to-search-btn">' +
      '<i class="bi bi-arrow-left"></i> Back to search</button>' +
      '</div>' +
      '<div class="mb-2">' +
      '<input type="text" class="form-control form-control-sm wb-new-name" placeholder="Restaurant name *">' +
      '<input type="hidden" class="wb-new-place-id">' +
      '</div>' +
      '<div class="form-check mb-2">' +
      '<input class="form-check-input wb-new-is-popup" type="checkbox">' +
      '<label class="form-check-label small">Pop-up restaurant (no fixed address)</label>' +
      '</div>' +
      '<div class="wb-new-website-section" style="display:none;">' +
      '<input type="url" class="form-control form-control-sm wb-new-website mb-2" placeholder="Website URL *">' +
      '</div>' +
      '<div class="wb-address-section">' +
      placesHtml +
      '<div class="mb-2">' +
      '<input type="text" class="form-control form-control-sm wb-new-street" placeholder="Street address">' +
      '</div>' +
      '<div class="row g-2 mb-2">' +
      '<div class="col"><input type="text" class="form-control form-control-sm wb-new-city" placeholder="City"></div>' +
      '<div class="col"><input type="text" class="form-control form-control-sm wb-new-province" placeholder="Province / State"></div>' +
      '</div>' +
      '<div class="row g-2">' +
      '<div class="col"><input type="text" class="form-control form-control-sm wb-new-country" placeholder="Country"></div>' +
      '<div class="col"><input type="text" class="form-control form-control-sm wb-new-postal" placeholder="Postal code"></div>' +
      '</div>' +
      '</div>' +
      '</div>' +

      '<div class="mb-3 mt-3">' +
      '<label class="form-label fw-semibold">Dishes to wishlist</label>' +
      '<div class="wb-dish-list">' +
      '<div class="dish-row">' +
      '<input type="text" class="form-control form-control-sm wb-dish" placeholder="Dish name">' +
      '<input type="text" class="form-control form-control-sm wb-dish-note mt-1" placeholder="Note (optional)">' +
      excitementPickerHtml() +
      '</div>' +
      '</div>' +
      '<button type="button" class="btn btn-link btn-sm ps-0 mt-1 wb-add-dish-btn">' +
      '<i class="bi bi-plus-circle"></i> Add another dish</button>' +
      '</div>' +

      '</div>';
  }

  function addBlock(prepend) {
    var container = document.getElementById('wbBlocksContainer');
    var wrapper = document.createElement('div');
    wrapper.innerHTML = blockTemplate();
    var block = wrapper.firstElementChild;
    block._mode = 'search';
    block._placesAutocomplete = null;
    block._placesSessionUsed = false;
    if (prepend && container.firstChild) {
      container.insertBefore(block, container.firstChild);
    } else {
      container.appendChild(block);
    }
    initBlock(block);
    updateRemoveButtons();
    updateSeparators();
    return block;
  }

  function updateRemoveButtons() {
    var blocks = document.querySelectorAll('#wbBlocksContainer .wb-restaurant-block');
    blocks.forEach(function (block) {
      var btn = block.querySelector('.wb-remove-block-btn');
      if (btn) btn.style.display = blocks.length > 1 ? '' : 'none';
    });
  }

  function updateSeparators() {
    var blocks = document.querySelectorAll('#wbBlocksContainer .wb-restaurant-block');
    blocks.forEach(function (block, i) {
      block.classList.toggle('border-top', i > 0);
      block.classList.toggle('mt-3', i > 0);
      block.classList.toggle('pt-3', i > 0);
    });
  }

  function initBlock(block) {
    var restaurantInput = block.querySelector('.wb-restaurant-input');
    var restaurantId = block.querySelector('.wb-restaurant-id');
    var suggestions = block.querySelector('.wb-restaurant-suggestions');
    var searchSection = block.querySelector('.wb-restaurant-search');
    var newSection = block.querySelector('.wb-new-restaurant-form');
    var existingDishes = block.querySelector('.wb-existing-dishes');

    // Restaurant search autocomplete
    var searchTimer;
    restaurantInput.addEventListener('input', function () {
      restaurantId.value = '';
      clearExistingDishes(existingDishes);
      clearTimeout(searchTimer);
      var q = restaurantInput.value.trim();
      if (q.length < 2) { suggestions.style.display = 'none'; return; }
      searchTimer = setTimeout(function () {
        fetch(RESTAURANT_SEARCH_URL + '?q=' + encodeURIComponent(q))
          .then(function (r) { return r.json(); })
          .then(function (data) {
            suggestions.innerHTML = '';
            var results = data.results || data;
            if (!results.length) { suggestions.style.display = 'none'; return; }
            results.forEach(function (r) {
              var a = document.createElement('a');
              a.className = 'dropdown-item';
              a.href = '#';
              var location = [r.city, r.province].filter(Boolean).join(', ');
              a.innerHTML = '<div>' + escapeHtml(r.name) + '</div>' +
                (location ? '<div class="text-muted small">' + escapeHtml(location) + '</div>' : '');
              a.addEventListener('click', function (e) {
                e.preventDefault();
                restaurantInput.value = r.name;
                restaurantId.value = r.id;
                suggestions.style.display = 'none';
                loadExistingDishes(existingDishes, r.id);
              });
              suggestions.appendChild(a);
            });
            suggestions.style.display = 'block';
          });
      }, 250);
    });

    document.addEventListener('click', function (e) {
      if (!suggestions.contains(e.target) && e.target !== restaurantInput) {
        suggestions.style.display = 'none';
      }
    });

    // Mode: search → new
    var newBtn = block.querySelector('.wb-new-restaurant-btn');
    newBtn.addEventListener('click', function () {
      block._mode = 'new';
      var nameField = block.querySelector('.wb-new-name');
      nameField.value = restaurantInput.value.trim();
      searchSection.style.display = 'none';
      newSection.style.display = '';
      clearExistingDishes(existingDishes);
      initPlacesForBlock(block);
    });

    // Mode: new → search
    var backBtn = block.querySelector('.wb-back-to-search-btn');
    backBtn.addEventListener('click', function () {
      block._mode = 'search';
      searchSection.style.display = '';
      newSection.style.display = 'none';
    });

    // Pop-up toggle
    var isPopupCheckbox = block.querySelector('.wb-new-is-popup');
    var websiteSection = block.querySelector('.wb-new-website-section');
    var addressSection = block.querySelector('.wb-address-section');
    isPopupCheckbox.addEventListener('change', function () {
      var isPopup = isPopupCheckbox.checked;
      websiteSection.style.display = isPopup ? '' : 'none';
      addressSection.style.display = isPopup ? 'none' : '';
    });

    // Remove block
    var removeBtn = block.querySelector('.wb-remove-block-btn');
    removeBtn.addEventListener('click', function () {
      block.remove();
      updateRemoveButtons();
      updateSeparators();
    });

    // Add dish row
    var addDishBtn = block.querySelector('.wb-add-dish-btn');
    var dishList = block.querySelector('.wb-dish-list');
    addDishBtn.addEventListener('click', function () {
      var row = document.createElement('div');
      row.className = 'dish-row mt-2';
      row.innerHTML = '<div class="input-group input-group-sm">' +
        '<input type="text" class="form-control wb-dish" placeholder="Dish name">' +
        '<button type="button" class="btn btn-outline-secondary remove-dish-btn"><i class="bi bi-x"></i></button>' +
        '</div>' +
        '<input type="text" class="form-control form-control-sm wb-dish-note mt-1" placeholder="Note (optional)">' +
        excitementPickerHtml();
      row.querySelector('.remove-dish-btn').addEventListener('click', function () { row.remove(); });
      dishList.appendChild(row);
    });
  }

  // ── Existing dishes on selected restaurant ─────────────────────────────────
  var STATUS_LABELS = { had: 'Had', wishlist: 'Wishlisted' };

  function clearExistingDishes(container) {
    container.innerHTML = '';
    container.style.display = 'none';
  }

  function loadExistingDishes(container, restaurantId) {
    container.innerHTML = '<p class="text-muted small mb-0">Loading existing dishes…</p>';
    container.style.display = '';
    fetch(restaurantDishesUrl(restaurantId) + '?source_detail=' + encodeURIComponent(urls[currentIdx]))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        renderExistingDishes(container, data.results || []);
      })
      .catch(function () {
        container.innerHTML = '';
        container.style.display = 'none';
      });
  }

  function renderExistingDishes(container, dishes) {
    if (!dishes.length) {
      container.innerHTML = '';
      container.style.display = 'none';
      return;
    }
    container.innerHTML = '<label class="form-label fw-semibold small mb-1">Existing dishes</label>' +
      '<div class="list-group">' +
      dishes.map(function (d) {
        return '<div class="list-group-item d-flex justify-content-between align-items-center py-1 px-2 wb-existing-dish" data-dish-id="' + d.id + '">' +
          '<div>' +
          '<span class="small">' + escapeHtml(d.name) + '</span> ' +
          '<span class="badge bg-secondary-subtle text-secondary-emphasis">' + (STATUS_LABELS[d.status] || d.status) + '</span>' +
          (d.status === 'wishlist'
            ? '<div class="wb-existing-note"></div><div class="wb-existing-excitement"></div>'
            : (d.notes ? '<div class="text-muted small">' + escapeHtml(d.notes) + '</div>' : '')) +
          '</div>' +
          '<button type="button" class="btn btn-sm ' + (d.recommended ? 'btn-warning' : 'btn-outline-secondary') + ' wb-toggle-dish-ref-btn" title="Mark/unmark as recommended by this post">' +
          '<i class="bi ' + (d.recommended ? 'bi-star-fill' : 'bi-star') + '"></i>' +
          '</button>' +
          '</div>';
      }).join('') +
      '</div>';
    container.style.display = '';

    dishes.forEach(function (d) {
      var row = container.querySelector('.wb-existing-dish[data-dish-id="' + d.id + '"]');
      var noteSlot = row.querySelector('.wb-existing-note');
      if (noteSlot) noteSlot.appendChild(editableNote(d.notes_url, d.notes));
      var excitementSlot = row.querySelector('.wb-existing-excitement');
      if (excitementSlot) excitementSlot.appendChild(savedExcitementPicker(d.excitement_url, d.excitement));
    });

    container.querySelectorAll('.wb-toggle-dish-ref-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var row = btn.closest('.wb-existing-dish');
        var dishId = row.dataset.dishId;
        btn.disabled = true;
        fetch(dishToggleUrl(dishId), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
          body: JSON.stringify({ source: 'Instagram', source_detail: urls[currentIdx] }),
        })
        .then(function (r) { return r.json(); })
        .then(function (data) {
          btn.disabled = false;
          if (!data.success) return;
          btn.classList.toggle('btn-warning', data.recommended);
          btn.classList.toggle('btn-outline-secondary', !data.recommended);
          btn.querySelector('i').className = data.recommended ? 'bi bi-star-fill' : 'bi bi-star';
        })
        .catch(function () {
          btn.disabled = false;
        });
      });
    });
  }

  // Click-to-edit note on a saved dish; Save persists via the dish's notes API.
  function editableNote(url, notes) {
    var el = document.createElement('div');
    el.className = 'small';

    function showText() {
      el.innerHTML = (notes ? '<span class="text-muted" style="white-space:pre-wrap;">' + escapeHtml(notes) + '</span> ' : '') +
        '<button type="button" class="btn btn-link btn-sm p-0 align-baseline wb-edit-note-btn">' +
        '<i class="bi bi-pencil"></i> ' + (notes ? 'Edit note' : 'Add note') + '</button>';
      el.querySelector('.wb-edit-note-btn').addEventListener('click', showEditor);
    }

    function showEditor() {
      el.innerHTML = '<textarea class="form-control form-control-sm wb-note-input" rows="2" placeholder="Note"></textarea>' +
        '<div class="mt-1">' +
        '<button type="button" class="btn btn-primary btn-sm py-0 wb-save-note-btn">Save</button>' +
        '<button type="button" class="btn btn-link btn-sm py-0 wb-cancel-note-btn">Cancel</button>' +
        '<span class="text-danger ms-1 wb-note-error"></span>' +
        '</div>';
      var input = el.querySelector('.wb-note-input');
      var saveBtn = el.querySelector('.wb-save-note-btn');
      input.value = notes;
      input.focus();
      input.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') showText();
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) saveBtn.click();
      });
      el.querySelector('.wb-cancel-note-btn').addEventListener('click', showText);
      saveBtn.addEventListener('click', function () {
        saveBtn.disabled = true;
        fetch(url, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
          body: JSON.stringify({ notes: input.value }),
        })
        .then(function (r) { return r.json(); })
        .then(function (data) {
          if (!data.success) throw new Error(data.error);
          notes = data.dish.notes;
          showText();
        })
        .catch(function () {
          saveBtn.disabled = false;
          el.querySelector('.wb-note-error').textContent = "Couldn't save note.";
        });
      });
    }

    notes = notes || '';
    showText();
    return el;
  }

  // Flame picker in saved-dish mode: without the hidden input, dish_excitement.js
  // persists each click straight to the dish's excitement API.
  function savedExcitementPicker(url, value) {
    var wrapper = document.createElement('div');
    wrapper.innerHTML = excitementPickerHtml();
    var picker = wrapper.firstElementChild;
    var rating = picker.querySelector('.excitement-rating');
    rating.querySelector('.excitement-value').remove();
    rating.dataset.url = url;
    rating.dataset.value = value || '';
    var flames = rating.querySelectorAll('.excitement-flame');
    rating.title = value ? 'Excitement: ' + value + '/' + flames.length + ' (click the same flame to clear)' : 'Rate your excitement';
    flames.forEach(function (flame) {
      var lit = value && parseInt(flame.dataset.level, 10) <= value;
      flame.querySelector('i').className = lit ? 'bi bi-fire text-danger' : 'bi bi-fire text-body-tertiary opacity-50';
    });
    return picker;
  }

  // ── Google Places (per-block) ──────────────────────────────────────────────
  function initPlacesForBlock(block) {
    if (block._placesAutocomplete || !MAPS_API_KEY) return;
    var el = block.querySelector('.wb-places-search');
    if (!el) return;

    if (mapsScriptLoaded) {
      setupPlacesForBlock(block, el);
    } else {
      pendingPlaceInits.push([block, el]);
      if (pendingPlaceInits.length === 1) {
        window._wbMapsLoaded = function () {
          delete window._wbMapsLoaded;
          mapsScriptLoaded = true;
          pendingPlaceInits.forEach(function (args) { setupPlacesForBlock(args[0], args[1]); });
          pendingPlaceInits = [];
        };
        var script = document.createElement('script');
        script.src = 'https://maps.googleapis.com/maps/api/js?key=' + encodeURIComponent(MAPS_API_KEY)
                   + '&libraries=places&loading=async&callback=_wbMapsLoaded';
        script.async = true;
        document.head.appendChild(script);
      }
    }
  }

  function setupPlacesForBlock(block, el) {
    if (block._placesAutocomplete) return;
    var sessionToken = new google.maps.places.AutocompleteSessionToken();
    block._placesAutocomplete = new google.maps.places.Autocomplete(el, {
      types: ['establishment'],
      componentRestrictions: { country: ['ca', 'us'] },
      fields: ['address_components', 'name', 'place_id'],
      sessionToken: sessionToken,
    });
    block._placesAutocomplete.addListener('place_changed', function () {
      var place = block._placesAutocomplete.getPlace();
      if (!place.address_components) return;

      function getComponent(types, nameType) {
        var comp = place.address_components.find(function (c) {
          return types.some(function (t) { return c.types.includes(t); });
        });
        return comp ? comp[nameType] : '';
      }

      var streetNumber = getComponent(['street_number'], 'long_name');
      var route = getComponent(['route'], 'long_name');

      if (place.name) block.querySelector('.wb-new-name').value = place.name;
      block.querySelector('.wb-new-street').value = [streetNumber, route].filter(Boolean).join(' ');
      block.querySelector('.wb-new-city').value = getComponent(['locality', 'sublocality_level_1'], 'long_name');
      block.querySelector('.wb-new-province').value = getComponent(['administrative_area_level_1'], 'short_name');
      block.querySelector('.wb-new-country').value = getComponent(['country'], 'long_name');
      block.querySelector('.wb-new-postal').value = getComponent(['postal_code'], 'long_name');
      var placeIdEl = block.querySelector('.wb-new-place-id');
      if (placeIdEl && place.place_id) placeIdEl.value = place.place_id;

      block._placesSessionUsed = true;
      sessionToken = new google.maps.places.AutocompleteSessionToken();

      if (place.place_id) checkExistingByPlaceId(block, place.place_id);
    });
  }

  // If the selected Google Place already matches a restaurant we have on file,
  // switch the block back to the "existing restaurant" flow instead of creating a duplicate.
  function checkExistingByPlaceId(block, placeId) {
    fetch(RESTAURANT_SEARCH_URL + '?place_id=' + encodeURIComponent(placeId))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        var results = data.results || data;
        if (results.length) switchToExistingRestaurant(block, results[0]);
      })
      .catch(function () {});
  }

  function switchToExistingRestaurant(block, r) {
    block._mode = 'search';
    block.querySelector('.wb-restaurant-input').value = r.name;
    block.querySelector('.wb-restaurant-id').value = r.id;
    block.querySelector('.wb-restaurant-search').style.display = '';
    block.querySelector('.wb-new-restaurant-form').style.display = 'none';
    loadExistingDishes(block.querySelector('.wb-existing-dishes'), r.id);
  }

  // ── Clear form ─────────────────────────────────────────────────────────────
  function clearForm() {
    document.getElementById('wbBlocksContainer').innerHTML = '';
    addBlock();
    document.getElementById('wbErrorMsg').style.display = 'none';
    var btn = document.getElementById('wbAddBtn');
    btn.disabled = false;
    btn.innerHTML = '<i class="bi bi-bookmark-plus"></i> Add to Wishlist';
  }

  // ── Add another restaurant button ──────────────────────────────────────────
  document.getElementById('wbAddRestaurantBtn').addEventListener('click', function () {
    addBlock(true);
  });

  // ── Skip ───────────────────────────────────────────────────────────────────
  document.getElementById('wbSkipBtn').addEventListener('click', function () {
    skippedCount++;
    advance();
  });

  // ── Add to Wishlist ────────────────────────────────────────────────────────
  document.getElementById('wbAddBtn').addEventListener('click', function () {
    var blocks = Array.from(document.querySelectorAll('#wbBlocksContainer .wb-restaurant-block'));
    var bodies = [];
    for (var i = 0; i < blocks.length; i++) {
      var body = getBlockBody(blocks[i]);
      if (body === null) return;
      bodies.push(body);
    }

    var btn = document.getElementById('wbAddBtn');
    btn.disabled = true;
    btn.textContent = 'Adding…';

    submitBodies(bodies, 0, btn);
  });

  function getBlockBody(block) {
    var dishes = Array.from(block.querySelectorAll('.dish-row')).map(function (row) {
      var noteEl = row.querySelector('.wb-dish-note');
      var excitementEl = row.querySelector('.excitement-value');
      return {
        name: row.querySelector('.wb-dish').value.trim(),
        note: noteEl ? noteEl.value.trim() : '',
        excitement: excitementEl && excitementEl.value ? parseInt(excitementEl.value, 10) : null,
      };
    }).filter(function (d) { return d.name; });

    if (block._mode === 'new') {
      var newName = block.querySelector('.wb-new-name').value.trim();
      if (!newName) {
        showError('Please enter a restaurant name.');
        return null;
      }
      var isPopup = block.querySelector('.wb-new-is-popup').checked;
      var website = block.querySelector('.wb-new-website').value.trim();
      if (isPopup && !website) {
        showError('Please enter a website URL for pop-up restaurants.');
        return null;
      }
      var placeIdEl = block.querySelector('.wb-new-place-id');
      return {
        url: urls[currentIdx],
        restaurant_id: null,
        restaurant_name: newName,
        is_pop_up: isPopup,
        website: website,
        street_address: block.querySelector('.wb-new-street').value.trim(),
        city: block.querySelector('.wb-new-city').value.trim(),
        province: block.querySelector('.wb-new-province').value.trim(),
        country: block.querySelector('.wb-new-country').value.trim(),
        postal_code: block.querySelector('.wb-new-postal').value.trim(),
        google_place_id: placeIdEl ? placeIdEl.value : '',
        places_session_used: block._placesSessionUsed ? 1 : 0,
        dishes: dishes,
      };
    } else {
      var restaurantId = block.querySelector('.wb-restaurant-id').value;
      var restaurantName = block.querySelector('.wb-restaurant-input').value.trim();
      if (!restaurantName) {
        showError('Please enter a restaurant name.');
        return null;
      }
      return {
        url: urls[currentIdx],
        restaurant_id: restaurantId || null,
        restaurant_name: restaurantName,
        dishes: dishes,
      };
    }
  }

  function submitBodies(bodies, idx, btn) {
    if (idx >= bodies.length) {
      addedCount += bodies.length;
      advance();
      return;
    }
    fetch(BULK_API_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
      body: JSON.stringify(bodies[idx]),
    })
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (data.success) {
        submitBodies(bodies, idx + 1, btn);
      } else {
        btn.disabled = false;
        btn.innerHTML = '<i class="bi bi-bookmark-plus"></i> Add to Wishlist';
        showError(data.error || 'Something went wrong.');
      }
    })
    .catch(function () {
      btn.disabled = false;
      btn.innerHTML = '<i class="bi bi-bookmark-plus"></i> Add to Wishlist';
      showError('Network error. Please try again.');
    });
  }

  function advance() {
    currentIdx++;
    if (currentIdx >= urls.length) {
      showDone();
    } else {
      loadUrl(currentIdx);
    }
  }

  function showDone() {
    var added = addedCount;
    var skipped = skippedCount;
    document.getElementById('wbSummary').innerHTML =
      '<i class="bi bi-check-circle-fill text-success display-3"></i>' +
      '<h4 class="mt-3">All done!</h4>' +
      '<p class="text-muted">' + added + ' restaurant' + (added !== 1 ? 's' : '') + ' wishlisted' +
      (skipped ? ', ' + skipped + ' URL' + (skipped !== 1 ? 's' : '') + ' skipped' : '') + '.</p>';
    showStep(2);
  }

  function showError(msg) {
    var el = document.getElementById('wbErrorMsg');
    el.textContent = msg;
    el.style.display = '';
  }
}());
