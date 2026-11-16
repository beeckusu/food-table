/*
 * Shared Google Places restaurant autocomplete.
 *
 *   FoodTablePlaces.attach(inputEl, apiKey, function (place) { ... })
 *
 * Loads the Maps script once (on first attach), then turns inputEl into an
 * establishment autocomplete. place = {name, address, city, province, country,
 * postalCode, placeId}. A fresh session token is used per type-and-select so
 * each pick counts as one billable Places session (callers should report
 * placesSessionUsed so the server logs it, as the review modal does).
 *
 * No-ops when there's no API key, so pages still work with manual entry.
 */
(function () {
    'use strict';

    var loaded = false;
    var loading = false;
    var pending = [];

    function load(apiKey) {
        if (loading) return;
        loading = true;
        window._ftPlacesLoaded = function () {
            delete window._ftPlacesLoaded;
            loaded = true;
            pending.splice(0).forEach(function (p) { setup(p.el, p.cb); });
        };
        var script = document.createElement('script');
        script.src = 'https://maps.googleapis.com/maps/api/js?key=' + encodeURIComponent(apiKey) +
            '&libraries=places&loading=async&callback=_ftPlacesLoaded';
        script.async = true;
        document.head.appendChild(script);
    }

    function setup(el, cb) {
        if (el._ftPlaces || !document.body.contains(el)) return;
        var token = new google.maps.places.AutocompleteSessionToken();
        var ac = new google.maps.places.Autocomplete(el, {
            types: ['establishment'],
            componentRestrictions: { country: ['ca', 'us'] },
            fields: ['address_components', 'name', 'place_id'],
            sessionToken: token
        });
        el._ftPlaces = ac;
        ac.addListener('place_changed', function () {
            var place = ac.getPlace();
            if (!place.address_components) return;
            var get = function (types, nameType) {
                var c = place.address_components.find(function (comp) {
                    return types.some(function (t) { return comp.types.indexOf(t) !== -1; });
                });
                return c ? c[nameType] : '';
            };
            cb({
                name: place.name || '',
                address: [get(['street_number'], 'long_name'), get(['route'], 'long_name')].filter(Boolean).join(' '),
                city: get(['locality', 'sublocality_level_1'], 'long_name'),
                province: get(['administrative_area_level_1'], 'short_name'),
                country: get(['country'], 'long_name'),
                postalCode: get(['postal_code'], 'long_name'),
                placeId: place.place_id || ''
            });
            token = new google.maps.places.AutocompleteSessionToken();
            ac.setOptions({ sessionToken: token });
        });
    }

    window.FoodTablePlaces = {
        enabled: function (apiKey) { return !!apiKey; },
        attach: function (el, apiKey, cb) {
            if (!apiKey || !el || el._ftPlaces) return;
            if (loaded) { setup(el, cb); return; }
            pending.push({ el: el, cb: cb });
            load(apiKey);
        }
    };
})();
